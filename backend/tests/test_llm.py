"""
Tests unitaires et d'intégration pour le service LLM (Qwen 2.5:7b / Ollama),
la protection des clés d'accès, la mémoire temporaire US-006 et les garde-fous officiels.
"""
import json
from typing import Any, Dict, List

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.core.observability import get_logs
from app.services.llm_service import LLMService, OFFICIAL_GUARDRAIL_PROMPT, llm_service

API = "/api/v1"
_REAL_HTTPX_CLIENT = httpx.Client


@pytest.fixture(autouse=True)
def _relax_session_limits():
    old = settings.SESSION_CREATE_PER_IP_PER_HOUR
    settings.SESSION_CREATE_PER_IP_PER_HOUR = 10_000
    yield
    settings.SESSION_CREATE_PER_IP_PER_HOUR = old


def _patch_httpx_client(monkeypatch, handler):
    """Remplace httpx.Client par un transport mocké déterministe tout en préservant TestClient."""
    class MockedClient(_REAL_HTTPX_CLIENT):
        def __init__(self, *args, **kwargs):
            kwargs.pop("transport", None)
            super().__init__(*args, transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("app.services.llm_service.httpx.Client", MockedClient)


def _ok_completion(content: str, model: str = "qwen2.5:7b") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 42, "completion_tokens": 24},
        },
    )


# ==============================================================================
# 1. Protection des clés d'accès & configuration
# ==============================================================================
def test_llm_api_key_is_protected_and_never_exposed(client, monkeypatch):
    secret = "sk-super-secret-smartcampus-key-999"
    monkeypatch.setattr(settings, "LLM_API_KEY", SecretStr(secret))

    # repr(settings) ne doit jamais afficher la clé en clair
    assert secret not in repr(settings)
    assert settings.has_llm_api_key() is True

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/tags"):
            # La clé doit être transmise uniquement dans l'en-tête sortant
            assert request.headers.get("Authorization") == f"Bearer {secret}"
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:7b"}]})
        return httpx.Response(401, json={"error": "unauthorized"})

    _patch_httpx_client(monkeypatch, handler)

    # /llm/health expose api_key_configured=True mais jamais la valeur du secret
    health = client.get(f"{API}/llm/health")
    assert health.status_code == 200
    body = health.json()
    assert body["api_key_configured"] is True
    assert body["model"] == settings.LLM_MODEL
    assert body["model_available"] is True
    assert secret not in json.dumps(body)

    # Même si le fournisseur répond 401, le secret n'apparaît ni dans la réponse ni dans les logs
    err = client.post(f"{API}/llm/chat", json={"message": "Bonjour"})
    assert err.status_code == 502
    assert err.json()["error"]["code"] == "LLM_004"
    assert secret not in err.text

    logs, _ = get_logs(service="llm", limit=20)
    assert all(secret not in json.dumps(entry) for entry in logs)


def test_local_ollama_headers_omit_placeholder_api_key(monkeypatch):
    monkeypatch.setattr(settings, "LLM_API_KEY", SecretStr("not-needed-for-local"))
    assert settings.has_llm_api_key() is False
    headers = LLMService._build_headers()
    assert "Authorization" not in headers


# ==============================================================================
# 2. Garde-fous officiels & construction du prompt
# ==============================================================================
def test_system_prompt_contains_official_info_guardrails():
    messages, count = llm_service.build_messages(
        user_message="Quels sont les frais de scolarité exacts ?",
        session_context={
            "profile": {"niveau": "Baccalauréat", "interets": ["Informatique"]},
            "messages": [
                {"role": "user", "content": "Bonjour"},
                {"role": "assistant", "content": "Bonjour ! Comment puis-je vous aider ?"},
            ],
        },
        official_context="- [IIT] Cycle Ingénieur en Génie Logiciel & Informatique (durée : 5 ans)",
    )

    assert count == 2
    assert messages[0]["role"] == "system"
    system_prompt = messages[0]["content"]
    assert "NE JAMAIS INVENTER NI PRÉSENTER COMME OFFICIELLES" in system_prompt
    assert "contact@smartcampus.tn" in system_prompt
    assert "PROFIL MÉMORISÉ DE L'UTILISATEUR" in system_prompt
    assert "Baccalauréat" in system_prompt
    assert "DONNÉES OFFICIELLES VÉRIFIÉES" in system_prompt
    assert messages[1]["content"] == "Bonjour"
    assert messages[2]["content"] == "Bonjour ! Comment puis-je vous aider ?"
    assert messages[3]["content"] == "Quels sont les frais de scolarité exacts ?"


def test_context_window_limits_history_messages(monkeypatch):
    monkeypatch.setattr(settings, "LLM_CONTEXT_WINDOW_MESSAGES", 4)
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"msg_{i}"} for i in range(10)]
    messages, used = llm_service.build_messages("question finale", session_context={"messages": history})
    assert used == 4
    contents = [m["content"] for m in messages[1:-1]]
    assert contents == ["msg_6", "msg_7", "msg_8", "msg_9"]


# ==============================================================================
# 3. Échanges successifs en français, suivi de contexte (US-006) & questions ambiguës
# ==============================================================================
def test_llm_chat_multi_turn_french_and_ambiguous_questions(client, monkeypatch):
    recorded_payloads: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        recorded_payloads.append(body)
        last_user = body["messages"][-1]["content"].lower()
        if "durée" in last_user:
            return _ok_completion("Le Cycle Ingénieur en Génie Logiciel à l'IIT dure 5 ans.")
        if "quoi choisir" in last_user or "hésite" in last_user:
            return _ok_completion(
                "Pour mieux vous orienter entre l'IIT et l'ISB, quel est votre baccalauréat "
                "et préférez-vous le développement logiciel ou la gestion ?"
            )
        if "bourse secrète" in last_user:
            return _ok_completion(
                "Cette information administrative n'est pas confirmée dans les données officielles "
                "actuellement disponibles ; veuillez vérifier auprès de contact@smartcampus.tn."
            )
        return _ok_completion(
            "Bonjour ! Avec un Baccalauréat et un intérêt pour l'informatique, l'IIT propose "
            "la Licence Informatique et le Cycle Ingénieur en Génie Logiciel."
        )

    _patch_httpx_client(monkeypatch, handler)

    # Tour 1 : question initiale en français (sans jeton -> session US-006 créée automatiquement)
    r1 = client.post(
        f"{API}/llm/chat",
        json={"message": "Bonjour, j'ai un Bac et je veux étudier l'informatique à l'IIT."},
    )
    assert r1.status_code == 200, r1.text
    vis_token = r1.headers.get("X-Session-Token")
    assert vis_token
    d1 = r1.json()
    assert d1["model"] == settings.LLM_MODEL
    assert d1["language_detected"] == "fr"
    assert d1["context_messages_used"] == 0
    assert d1["profile"].get("niveau") == "Baccalauréat"

    # Tour 2 : question de suivi utilisant le contexte mémorisé
    r2 = client.post(
        f"{API}/llm/chat",
        headers={"X-Session-Token": vis_token},
        json={"message": "Quelle est la durée de ce cursus ?"},
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["context_messages_used"] == 2  # Tour 1 (user + assistant) transmis au LLM
    assert "5 ans" in d2["response"]

    # Vérifie que le payload envoyé au LLM au tour 2 contient bien l'historique et le profil US-006
    turn2_msgs = recorded_payloads[1]["messages"]
    assert "Baccalauréat" in turn2_msgs[0]["content"]
    assert turn2_msgs[1]["role"] == "user"
    assert "informatique" in turn2_msgs[1]["content"].lower()
    assert turn2_msgs[2]["role"] == "assistant"

    # Tour 3 : question ambiguë -> demande de clarification
    r3 = client.post(
        f"{API}/llm/chat",
        headers={"X-Session-Token": vis_token},
        json={"message": "J'hésite, quoi choisir ?"},
    )
    assert r3.status_code == 200
    assert r3.json()["context_messages_used"] == 4
    assert "?" in r3.json()["response"]

    # Tour 4 : question administrative non vérifiée -> garde-fou officiel
    r4 = client.post(
        f"{API}/llm/chat",
        headers={"X-Session-Token": vis_token},
        json={"message": "Quel est le montant exact de la bourse secrète 2027 ?"},
    )
    assert r4.status_code == 200
    assert "pas confirmée" in r4.json()["response"]

    # Vérifie que la mémoire US-006 (/sessions/me/messages) a bien enregistré les 4 échanges (8 messages)
    hist = client.get(f"{API}/sessions/me/messages", headers={"X-Session-Token": vis_token})
    assert hist.status_code == 200
    assert len(hist.json()) == 8


def test_conversation_endpoint_uses_llm_and_updates_memory(client, monkeypatch):
    captured: List[Dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured.append(body)
        return _ok_completion(f"Réponse contextualisée (historique={len(body['messages']) - 2} msgs).")

    _patch_httpx_client(monkeypatch, handler)

    conv = client.post(f"{API}/conversations")
    assert conv.status_code == 201
    tok = conv.headers["X-Session-Token"]
    cid = conv.json()["conversation_id"]

    m1 = client.post(
        f"{API}/conversations/{cid}/messages",
        headers={"X-Session-Token": tok},
        json={"message": "Bonjour, je cherche une formation en Génie Logiciel."},
    )
    assert m1.status_code == 200
    assert m1.json()["metadata"]["llm_available"] is True
    assert m1.json()["metadata"]["context_messages_used"] == 0

    m2 = client.post(
        f"{API}/conversations/{cid}/messages",
        headers={"X-Session-Token": tok},
        json={"message": "Et quelles sont les conditions d'admission ?"},
    )
    assert m2.status_code == 200
    assert m2.json()["metadata"]["context_messages_used"] == 2

    mem = client.get(f"{API}/conversations/{cid}/memory", headers={"X-Session-Token": tok})
    assert mem.status_code == 200
    mem_body = mem.json()
    assert len(mem_body["recent_messages"]) == 4
    assert "Génie Logiciel" in (mem_body["profile"].get("formation_envisagee") or "")


# ==============================================================================
# 4. Gestion des pannes, indisponibilité et timeouts du LLM
# ==============================================================================
def test_llm_unavailable_connection_error_returns_503(client, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    _patch_httpx_client(monkeypatch, handler)

    res = client.post(f"{API}/llm/chat", json={"message": "Bonjour"})
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "LLM_003"

    health = client.get(f"{API}/llm/health")
    assert health.status_code == 200
    assert health.json()["status"] == "unavailable"


def test_llm_timeout_returns_504(client, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Read timed out", request=request)

    _patch_httpx_client(monkeypatch, handler)

    res = client.post(f"{API}/llm/chat", json={"message": "Expliquez le cycle ingénieur"})
    assert res.status_code == 504
    assert res.json()["error"]["code"] == "LLM_002"


def test_llm_overloaded_and_malformed_responses(client, monkeypatch):
    def overload_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "model loading"})

    _patch_httpx_client(monkeypatch, overload_handler)
    r503 = client.post(f"{API}/llm/chat", json={"message": "Bonjour"})
    assert r503.status_code == 503
    assert r503.json()["error"]["code"] == "LLM_001"

    def empty_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "   "}}]})

    _patch_httpx_client(monkeypatch, empty_handler)
    r502 = client.post(f"{API}/llm/chat", json={"message": "Bonjour"})
    assert r502.status_code == 502
    assert r502.json()["error"]["code"] == "LLM_005"


def test_conversation_fallback_and_strict_mode_on_llm_outage(client, monkeypatch):
    def down_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Ollama down", request=request)

    _patch_httpx_client(monkeypatch, down_handler)

    conv = client.post(f"{API}/conversations")
    tok = conv.headers["X-Session-Token"]
    cid = conv.json()["conversation_id"]

    # Mode résilient par défaut sur /conversations/{id}/messages
    monkeypatch.setattr(settings, "LLM_STRICT_MODE", False)
    res_fb = client.post(
        f"{API}/conversations/{cid}/messages",
        headers={"X-Session-Token": tok},
        json={"message": "Bonjour"},
    )
    assert res_fb.status_code == 200
    assert res_fb.json()["metadata"]["llm_available"] is False
    assert res_fb.json()["metadata"]["fallback_reason"] == "LLM_003"

    # Mode strict : renvoie 503 LLM_003
    monkeypatch.setattr(settings, "LLM_STRICT_MODE", True)
    res_strict = client.post(
        f"{API}/conversations/{cid}/messages",
        headers={"X-Session-Token": tok},
        json={"message": "Bonjour"},
    )
    assert res_strict.status_code == 503
    assert res_strict.json()["error"]["code"] == "LLM_003"
