"""Account-bound capabilities; browser tokens never act as API keys."""
import asyncio
import hashlib
import json
import secrets
import sqlite3
import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .storage import db, digest, encrypt, decrypt, audit, cleanup, limit
from .vision import engine, VisionError, cosine, direction, DIRECTIONS, MATCH_THRESHOLD

router = APIRouter()
SCOPES = {"register", "authenticate", "manage"}


def fail(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class FlowRequest(StrictModel):
    account: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9_.:@-]+$")
    fid: str | None = Field(default=None, max_length=100)
    grant: str | None = Field(default=None, max_length=100)


class GrantRequest(StrictModel):
    account: str = Field(min_length=1, max_length=128)
    fid: str = Field(min_length=1, max_length=100)


class Consent(StrictModel):
    version: int
    accepted: bool
    glasses: bool = False


class Frame(StrictModel):
    image: str = Field(min_length=10, max_length=2_800_000)
    sequence: int = Field(ge=0, le=1000)


class Complete(StrictModel):
    confirmed: bool = False


class Result(StrictModel):
    code: str = Field(min_length=20, max_length=100)


def api_key(req, scope):
    header = req.headers.get("authorization", "")
    if not header.startswith("Bearer ") or len(header) > 160:
        fail(401, "API_KEY_REQUIRED", "서버 API 키를 확인해 주세요.")
    with db() as c:
        row = c.execute("SELECT * FROM api_keys WHERE hash=? AND revoked IS NULL", (digest(header[7:]),)).fetchone()
    if row is None:
        fail(401, "API_KEY_INVALID", "서버 API 키를 확인해 주세요.")
    if scope not in json.loads(row["scopes"]):
        fail(403, "SCOPE_REQUIRED", "이 작업에 필요한 권한이 없습니다.")
    if not limit("key:"+row["id"], 120):
        fail(429, "RATE_LIMITED", "잠시 후 다시 시도해 주세요.")
    return row


def browser_token(req):
    # JSON fetches require exact origin; WebSocket uses the same origin gate.
    origin = req.headers.get("origin")
    expected = str(req.base_url).rstrip("/").replace("ws://", "http://").replace("wss://", "https://")
    # Browsers omit Origin on same-origin GET. Bearer authorization and lack of
    # CORS still protect this read; every mutation requires an exact Origin.
    if origin != expected and not (req.method == "GET" and origin is None):
        fail(403, "ORIGIN_REJECTED", "원래 요청 페이지에서 다시 시작해 주세요.")
    value = req.headers.get("authorization", "")
    if not value.startswith("Bearer ") or len(value) > 160:
        fail(401, "SESSION_REQUIRED", "요청 링크를 다시 열어 주세요.")
    return digest(value[7:])


def get_flow(c, token, consent=False):
    row = c.execute("SELECT f.* FROM flows f JOIN api_keys k ON f.owner=k.id WHERE f.token=? AND f.expires>? AND k.revoked IS NULL", (token, time.time())).fetchone()
    if row is None or row["state"] not in ("pending", "scanning", "ready"):
        fail(410, "SESSION_EXPIRED", "요청이 종료되었거나 만료되었습니다. 다시 시작해 주세요.")
    if consent and not row["consent"]:
        fail(403, "CONSENT_REQUIRED", "생체정보 처리 동의서를 먼저 확인해 주세요.")
    if consent:
        latest = c.execute("SELECT MAX(version) FROM policies").fetchone()[0]
        if latest != row["policy"]:
            fail(409, "POLICY_CHANGED", "동의서가 변경되었습니다. 새 요청으로 다시 동의해 주세요.")
    return row


def current_profile(c, flow):
    profile = c.execute("SELECT * FROM profiles WHERE fid=? AND owner=? AND account=?", (flow["fid"], flow["owner"], flow["account"])).fetchone()
    if profile is None or profile["revision"] != flow["revision"]:
        fail(409, "PROFILE_CHANGED", "계정 정보가 변경되었습니다. 새 요청으로 다시 시작해 주세요.")
    return profile


@router.post("/v1/management-grants")
def grant(req: Request, body: GrantRequest):
    key = api_key(req, "manage")
    with db(immediate=True) as c:
        profile = c.execute("SELECT 1 FROM profiles WHERE fid=? AND owner=? AND account=?", (body.fid, key["id"], body.account)).fetchone()
        if not profile:
            fail(404, "PROFILE_NOT_FOUND", "연결된 프로필을 찾을 수 없습니다.")
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO grants VALUES(?,?,?,?,?)", (digest(token), key["id"], body.account, body.fid, time.time()+120))
        audit(c, "management_grant_issued", key["id"])
    return {"grant": token, "expires_in": 120, "requirement": "호출 서버에서 최근 계정 재인증을 완료한 경우에만 사용자에게 전달해 주세요."}


@router.post("/v1/{operation}/request")
def request_flow(operation: Literal["register", "reregister", "delete", "authenticate"], req: Request, body: FlowRequest):
    scope = "register" if operation == "register" else "authenticate" if operation == "authenticate" else "manage"
    key = api_key(req, scope)
    with db(immediate=True) as c:
        cleanup(c)
        if c.execute("SELECT COUNT(*) FROM flows WHERE owner=?", (key["id"],)).fetchone()[0] >= 100:
            fail(429, "TOO_MANY_SESSIONS", "진행 중인 요청을 마친 뒤 다시 시도해 주세요.")
        policy = c.execute("SELECT MAX(version) FROM policies").fetchone()[0]
        if not policy:
            fail(409, "POLICY_REQUIRED", "운영자가 생체정보 처리 정책을 먼저 설정해야 합니다.")
        profile = c.execute("SELECT * FROM profiles WHERE owner=? AND account=?", (key["id"], body.account)).fetchone()
        if operation == "register":
            if profile or body.fid or body.grant:
                fail(409, "ALREADY_ENROLLED", "이미 등록된 계정은 재등록을 이용해 주세요.")
        else:
            if not profile or profile["fid"] != body.fid:
                fail(404, "PROFILE_NOT_FOUND", "이 계정에 연결된 프로필을 찾을 수 없습니다.")
        if operation in ("delete", "reregister"):
            removed = c.execute("DELETE FROM grants WHERE token=? AND owner=? AND account=? AND fid=? AND expires>?", (digest(body.grant or ""), key["id"], body.account, body.fid, time.time())).rowcount
            if removed != 1:
                fail(403, "REAUTH_REQUIRED", "연결 서비스에서 본인 확인을 다시 완료해 주세요.")
        token = secrets.token_urlsafe(32)
        challenge = secrets.choice(["left", "right", "up"])
        now = time.time()
        c.execute("INSERT INTO flows(token,owner,account,operation,fid,revision,policy,expires,state,challenge,created) VALUES(?,?,?,?,?,?,?,?,?,?,?)", (digest(token), key["id"], body.account, operation, body.fid, profile["revision"] if profile else None, policy, now+600, "pending", challenge, now))
        audit(c, "flow_created:"+operation, key["id"])
    return {"session_url": str(req.base_url)+"flow#"+token, "session_token": token, "expires_in": 600, "assurance": "experimental", "authentication_available": False}


@router.get("/v1/flow")
def flow_info(req: Request):
    token = browser_token(req)
    with db() as c:
        flow = get_flow(c, token)
        policy = c.execute("SELECT body FROM policies WHERE version=?", (flow["policy"],)).fetchone()
    return {"operation": flow["operation"], "policy_version": flow["policy"], "policy": json.loads(policy[0]), "consented": bool(flow["consent"]), "challenge": flow["challenge"] if flow["consent"] else None, "expires_at": flow["expires"], "directions": DIRECTIONS, "glasses_detection": "unavailable", "pad": "unavailable"}


@router.post("/v1/flow/consent")
def consent(req: Request, body: Consent):
    token = browser_token(req)
    with db(immediate=True) as c:
        flow = get_flow(c, token)
        latest = c.execute("SELECT MAX(version) FROM policies").fetchone()[0]
        if not body.accepted or body.version != flow["policy"] or body.version != latest:
            fail(409, "CONSENT_INVALID", "최신 동의서를 확인하고 동의해 주세요.")
        if flow["consent"]:
            fail(409, "ALREADY_CONSENTED", "동의가 이미 기록되었습니다.")
        c.execute("INSERT INTO consents(flow,owner,account,fid,policy,operation,accepted) VALUES(?,?,?,?,?,?,?)", (token, flow["owner"], flow["account"], flow["fid"], body.version, flow["operation"], time.time()))
        payload = {"samples": [], "sequence": 0, "hashes": [], "glasses": body.glasses, "last_at": 0, "baseline": None, "active": False}
        c.execute("UPDATE flows SET consent=1,state='scanning',payload=? WHERE token=?", (encrypt(payload, token), token))
        audit(c, "consent_accepted", flow["owner"])
    return {"consented": True, "challenge": flow["challenge"]}


def process_frame(token, body):
    if not limit("frame:"+token, 90):
        fail(429, "RATE_LIMITED", "촬영 속도를 줄여 주세요.")
    # Verify consent before touching or decoding an image, then recheck after inference.
    with db() as c:
        flow = get_flow(c, token, consent=True)
        if flow["operation"] == "delete":
            fail(409, "NO_CAPTURE", "삭제 요청에서는 촬영하지 않습니다.")
        payload = decrypt(flow["payload"], token)
        if body.sequence != payload["sequence"]:
            fail(409, "SEQUENCE_REJECTED", "프레임 순서가 올바르지 않습니다.")
    try:
        observation = engine.extract(body.image)
    except VisionError as exc:
        fail(422, "QUALITY_REJECTED", str(exc))
    except RuntimeError:
        fail(503, "MODEL_UNAVAILABLE", "AI 모델을 설치하거나 무결성을 확인해 주세요.")
    with db(immediate=True) as c:
        flow = get_flow(c, token, consent=True)
        payload = decrypt(flow["payload"], token)
        if body.sequence != payload["sequence"]:
            fail(409, "SEQUENCE_REJECTED", "프레임이 이미 처리되었습니다.")
        now = time.time()
        if now-payload["last_at"] < 0.3:
            fail(429, "FRAME_TOO_FAST", "잠시 멈춘 뒤 다시 촬영해 주세요.")
        image_hash = hashlib.sha256(body.image.encode()).hexdigest()
        if image_hash in payload["hashes"]:
            fail(409, "REPLAY_REJECTED", "동일한 프레임을 다시 사용할 수 없습니다.")
        if len(payload["hashes"]) >= 180:
            fail(409, "FRAME_LIMIT", "촬영 한도에 도달했습니다. 새 요청으로 다시 시작해 주세요.")
        if payload["baseline"] is None:
            if abs(observation["pose"][0]) > 0.15 or not 0.25 < observation["pose"][1] < 0.80:
                fail(422, "FRONT_REQUIRED", "먼저 정면을 바라봐 주세요.")
            payload["baseline"] = observation["pose"]
        detected = direction(observation["pose"], payload["baseline"])
        samples = payload["samples"]
        if samples and cosine(samples[0]["embedding"], observation["embedding"]) < MATCH_THRESHOLD:
            fail(422, "IDENTITY_CHANGED", "동일한 분의 얼굴인지 확인할 수 없습니다. 다시 촬영해 주세요.")
        if flow["operation"] in ("register", "reregister"):
            total = 18 if payload["glasses"] else 9
            target = DIRECTIONS[len(samples) % 9]
            if len(samples) < total and detected == target:
                samples.append({"direction": detected, "embedding": observation["embedding"]})
            ready = len(samples) == total
            next_direction = None if ready else DIRECTIONS[len(samples) % 9]
        else:
            profile = current_profile(c, flow)
            stored = decrypt(profile["encrypted"], profile["fid"])
            scores = [cosine(e, observation["embedding"]) for e in stored["embeddings"]]
            # Reject a mismatch immediately; matching alone is never authentication.
            if max(scores) < MATCH_THRESHOLD:
                fail(401, "FACE_MISMATCH", "등록된 얼굴과 일치하는지 확인할 수 없습니다.")
            if not samples:
                samples.append({"direction": "front", "embedding": observation["embedding"]})
            if payload["last_at"] and now-payload["last_at"] > 3:
                fail(409, "CONTINUITY_LOST", "영상이 중단되었습니다. 새 요청으로 다시 시작해 주세요.")
            if detected == flow["challenge"] and len(payload["hashes"]) >= 3 and now-payload.get("started_at", now) >= 1.0:
                payload["active"] = True
            ready = payload["active"]
            next_direction = flow["challenge"]
        payload.setdefault("started_at", now)
        payload["hashes"].append(image_hash)
        payload["sequence"] += 1
        payload["last_at"] = now
        c.execute("UPDATE flows SET payload=?,state=? WHERE token=?", (encrypt(payload, token), "ready" if ready else "scanning", token))
    return {"accepted": True, "sequence": payload["sequence"], "completed": len(samples), "ready": ready, "direction": detected, "next_direction": next_direction, "remove_glasses": payload["glasses"] and len(samples) == 9, "authenticated": False, "pad": "unavailable", "quality": observation["quality"]}


@router.post("/v1/flow/frame")
def frame(req: Request, body: Frame):
    return process_frame(browser_token(req), body)


@router.post("/v1/authenticate/image")
def image_comparison(req: Request, body: Frame):
    token = browser_token(req)
    with db() as c:
        flow = get_flow(c, token, True)
        if flow["operation"] != "authenticate":
            fail(409, "WRONG_OPERATION", "얼굴 인증 요청에서만 사용할 수 있습니다.")
    result = process_frame(token, body)
    return {**result, "assurance": "comparison_only", "message": "얼굴 비교 결과입니다. 위조 탐지가 검증되지 않아 로그인 인증으로 사용할 수 없습니다."}


@router.post("/v1/flow/complete")
def complete(req: Request, body: Complete):
    token = browser_token(req)
    with db(immediate=True) as c:
        flow = get_flow(c, token, consent=flow_consent_required(c, token))
        operation = flow["operation"]
        if not body.confirmed:
            fail(400, "CONFIRMATION_REQUIRED", "작업 내용을 최종 확인해 주세요.")
        if operation == "authenticate":
            fail(503, "PAD_NOT_VALIDATED", "위조 탐지 성능이 검증되지 않아 인증을 허용할 수 없습니다. 연결 서비스의 다른 인증 수단을 이용해 주세요.")
        fid = flow["fid"]
        if operation == "delete":
            current_profile(c, flow)
            c.execute("DELETE FROM profiles WHERE fid=?", (fid,))
            c.execute("UPDATE consents SET withdrawn=? WHERE owner=? AND account=? AND withdrawn IS NULL", (time.time(), flow["owner"], flow["account"]))
            # Remove all outstanding biometric drafts and results for the account.
            c.execute("DELETE FROM flows WHERE owner=? AND account=? AND token<>?", (flow["owner"], flow["account"], token))
            c.execute("DELETE FROM results WHERE fid=?", (fid,))
        else:
            if flow["state"] != "ready":
                fail(409, "SCAN_INCOMPLETE", "모든 방향의 촬영을 완료해 주세요.")
            payload = decrypt(flow["payload"], token)
            if len(payload["samples"]) != (18 if payload["glasses"] else 9):
                fail(409, "SCAN_INCOMPLETE", "촬영 데이터가 충분하지 않습니다.")
            fid = fid or "fs_"+secrets.token_urlsafe(24)
            encrypted = encrypt({"model": "sface-2021dec", "embeddings": [s["embedding"] for s in payload["samples"]]}, fid)
            if operation == "reregister":
                current_profile(c, flow)
                c.execute("UPDATE profiles SET encrypted=?,revision=revision+1,updated=? WHERE fid=?", (encrypted, time.time(), fid))
            else:
                try:
                    c.execute("INSERT INTO profiles VALUES(?,?,?,?,?,?,?)", (fid, flow["owner"], flow["account"], encrypted, 1, time.time(), time.time()))
                except sqlite3.IntegrityError:
                    fail(409, "ALREADY_ENROLLED", "이미 등록된 계정입니다.")
            c.execute("UPDATE consents SET fid=? WHERE flow=?", (fid, token))
        code = secrets.token_urlsafe(32)
        c.execute("INSERT INTO results VALUES(?,?,?,?,?)", (digest(code), flow["owner"], operation, fid, time.time()+60))
        c.execute("UPDATE flows SET state='completed',payload=NULL WHERE token=?", (token,))
        audit(c, "completed:"+operation, flow["owner"])
    return {"code": code, "expires_in": 60, "authenticated": False}


def flow_consent_required(c, token):
    row = c.execute("SELECT operation FROM flows WHERE token=?", (token,)).fetchone()
    return row is None or row[0] != "delete"


@router.post("/v1/flow/cancel")
def cancel(req: Request):
    token = browser_token(req)
    with db(immediate=True) as c:
        flow = get_flow(c, token)
        c.execute("UPDATE flows SET state='cancelled',payload=NULL WHERE token=?", (token,))
        c.execute("UPDATE consents SET withdrawn=? WHERE flow=?", (time.time(), token))
        audit(c, "cancelled:"+flow["operation"], flow["owner"])
    return {"cancelled": True}


@router.post("/v1/{operation}/result")
def exchange(operation: Literal["register", "reregister", "delete", "authenticate"], req: Request, body: Result):
    key = api_key(req, "register" if operation == "register" else "authenticate" if operation == "authenticate" else "manage")
    with db(immediate=True) as c:
        row = c.execute("SELECT * FROM results WHERE code=? AND owner=? AND operation=? AND expires>?", (digest(body.code), key["id"], operation, time.time())).fetchone()
        if row is None:
            fail(410, "RESULT_EXPIRED", "결과 코드가 만료되었거나 이미 사용되었습니다.")
        c.execute("DELETE FROM results WHERE code=?", (digest(body.code),))
    return {"fid": row["fid"], "operation": operation, "authenticated": False}


@router.websocket("/v1/authenticate/live")
async def live(socket: WebSocket):
    expected = str(socket.base_url).rstrip("/").replace("ws://", "http://").replace("wss://", "https://")
    host = socket.client.host if socket.client else "unknown"
    if socket.headers.get("origin") != expected or (socket.url.scheme != "wss" and host not in ("127.0.0.1", "::1")) or not limit("ws:"+host, 20):
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        message = await asyncio.wait_for(socket.receive_json(), timeout=10)
        token = digest(message.get("token", ""))
        with db() as c:
            flow = get_flow(c, token, True)
            if flow["operation"] != "authenticate":
                fail(403, "WRONG_OPERATION", "인증 요청에서만 연결할 수 있습니다.")
        await socket.send_json({"challenge": flow["challenge"], "authenticated": False, "pad": "unavailable"})
        for _ in range(180):
            message = await asyncio.wait_for(socket.receive_json(), timeout=10)
            frame_data = Frame.model_validate(message)
            result = await run_in_threadpool(process_frame, token, frame_data)
            await socket.send_json(result)
            if result["ready"]:
                await socket.send_json({"authenticated": False, "code": "PAD_NOT_VALIDATED"})
                break
    except HTTPException as exc:
        await socket.send_json({"error": exc.detail, "authenticated": False})
    except (asyncio.TimeoutError, ValueError, TypeError, AttributeError):
        await socket.send_json({"error": "입력 형식 또는 연결 시간을 확인해 주세요.", "authenticated": False})
    except WebSocketDisconnect:
        return
    finally:
        try:
            await socket.close(code=1000)
        except RuntimeError:
            pass
