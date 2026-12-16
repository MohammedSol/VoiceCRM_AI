"""Voice orchestration: STT → CRM workflows → TTS."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx

from app.config import settings
from app.stt import Transcriber, WhisperTranscriber
from app.tts import PiperSynthesizer, Synthesizer


class VoiceOrchestrationError(RuntimeError):
    """Voice orchestration failed."""


class BackendUnavailableError(VoiceOrchestrationError):
    """Backend API is not reachable."""


@dataclass
class VoiceSession:
    """Conversation state for one voice session."""

    session_id: UUID | None = None
    selected_opportunity_id: str | None = None
    selected_opportunity_name: str | None = None
    pending_action_id: UUID | None = None
    pending_action_type: str | None = None
    pending_amount: Decimal | None = None
    previous_amount: Decimal | None = None


class VoiceOrchestrator:
    """Orchestrates voice → CRM workflow → voice."""

    def __init__(
        self,
        backend_url: str,
        transcriber: Transcriber | None = None,
        synthesizer: Synthesizer | None = None,
    ) -> None:
        self._backend_url = backend_url.rstrip("/")
        self._transcriber = transcriber or WhisperTranscriber(
            settings.model_size, settings.device, settings.compute_type
        )
        self._synthesizer = synthesizer or PiperSynthesizer(
            settings.piper_voice, settings.piper_model_dir
        )
        self._client: httpx.AsyncClient | None = None
        self._sessions: dict[str, VoiceSession] = {}

    async def __aenter__(self) -> VoiceOrchestrator:
        self._client = httpx.AsyncClient(base_url=self._backend_url, timeout=30.0)
        return self

    async def __aexit__(self, *args: Any) -> None:
        if self._client:
            await self._client.aclose()

    async def process_audio(self, audio_path: str, session_key: str) -> bytes:
        """Full pipeline: audio → STT → intent → workflow → TTS → audio."""
        text, _ = await self._safe_transcribe(audio_path)
        if not text.strip():
            return await self._synthesize("I didn't catch that. Please try again.")

        session = self._get_or_create_session(session_key)
        response_text = await self._handle_intent(text, session)
        return await self._synthesize(response_text)

    async def _safe_transcribe(self, audio_path: str) -> tuple[str, str]:
        try:
            return await asyncio.to_thread(
                self._transcriber.transcribe, Path(audio_path)
            )
        except Exception as error:
            raise VoiceOrchestrationError("Transcription failed") from error

    async def _synthesize(self, text: str) -> bytes:
        try:
            return await asyncio.to_thread(self._synthesizer.synthesize, text)
        except Exception as error:
            raise VoiceOrchestrationError("Synthesis failed") from error

    def _get_or_create_session(self, session_key: str) -> VoiceSession:
        if session_key not in self._sessions:
            self._sessions[session_key] = VoiceSession()
        return self._sessions[session_key]

    async def _ensure_backend_session(self, session: VoiceSession) -> UUID:
        if session.session_id is None:
            if not self._client:
                raise BackendUnavailableError("Backend client not initialized")
            response = await self._client.post("/v1/sessions")
            response.raise_for_status()
            session.session_id = UUID(response.json()["session_id"])
        return session.session_id

    async def _handle_intent(self, text: str, session: VoiceSession) -> str:
        text_lower = text.lower().strip()

        # Confirmation / cancellation of pending action
        if session.pending_action_id:
            if self._is_confirmation(text_lower):
                return await self._confirm_action(session)
            if self._is_cancellation(text_lower):
                return await self._cancel_action(session)
            return "Please confirm or cancel the pending action."

        # Search
        if self._is_search_intent(text_lower):
            return await self._handle_search(text_lower, session)

        # Select opportunity
        if self._is_selection_intent(text_lower):
            return await self._handle_selection(text_lower, session)

        # Update amount
        if self._is_amount_update(text_lower):
            return await self._handle_amount_update(text_lower, session)

        # Create opportunity
        if self._is_creation_intent(text_lower):
            return await self._handle_creation(text_lower, session)

        return (
            "I'm not sure what you want to do. Try searching, selecting, "
            "updating an amount, or creating an opportunity."
        )

    def _is_confirmation(self, text: str) -> bool:
        confirm_words = {
            "yes",
            "confirm",
            "ok",
            "okay",
            "sure",
            "go ahead",
            "do it",
            "proceed",
        }
        return any(word in text for word in confirm_words)

    def _is_cancellation(self, text: str) -> bool:
        cancel_words = {
            "no",
            "cancel",
            "abort",
            "stop",
            "don't",
            "do not",
            "never mind",
        }
        return any(word in text for word in cancel_words)

    def _is_search_intent(self, text: str) -> bool:
        return any(
            phrase in text
            for phrase in [
                "find",
                "search",
                "look for",
                "show me",
                "list",
                "opportunities for",
                "opportunity for",
            ]
        )

    def _is_selection_intent(self, text: str) -> bool:
        return any(
            phrase in text
            for phrase in [
                "select",
                "choose",
                "pick",
                "take",
                "go with",
                "the first",
                "the second",
                "the third",
                "number",
            ]
        )

    def _is_amount_update(self, text: str) -> bool:
        return "amount" in text or "change" in text or "update" in text or "set" in text

    def _is_creation_intent(self, text: str) -> bool:
        return "create" in text or "new opportunity" in text

    async def _handle_search(self, text: str, session: VoiceSession) -> str:
        await self._ensure_backend_session(session)

        search_term = self._extract_search_term(text)
        if not search_term:
            return "What would you like me to search for?"

        try:
            if not self._client:
                return "Backend not available"
            response = await self._client.post(
                "/v1/client-requests",
                json={
                    "company": {
                        "name": search_term,
                        "legal_form": None,
                        "industry": None,
                        "website": None,
                        "employee_count": None,
                    },
                    "contact": {
                        "first_name": "Voice",
                        "last_name": "User",
                        "email": "voice@local.test",
                    },
                    "address": {
                        "street": "N/A",
                        "postal_code": "N/A",
                        "city": "N/A",
                        "country_code": "US",
                    },
                    "request": {
                        "subject": "Voice search",
                        "message": f"Search for {search_term}",
                    },
                },
            )
            response.raise_for_status()
            request_id = response.json()["request_id"]

            response = await self._client.get(f"/v1/client-requests/{request_id}")
            response.raise_for_status()
            data = response.json()
            analysis = data.get("analysis")
            opportunities = (analysis or {}).get("crm_opportunities", [])

            if not opportunities:
                return f"No opportunities found for '{search_term}'."

            session.selected_opportunity_id = None
            session.selected_opportunity_name = None

            if len(opportunities) == 1:
                opp = opportunities[0]
                session.selected_opportunity_id = opp["id"]
                session.selected_opportunity_name = opp["name"]
                return (
                    f"Found one opportunity: {opp['name']} for "
                    f"{opp['account_name']}. Selected automatically."
                )
            else:
                lines = [
                    f"Found {len(opportunities)} opportunities for '{search_term}':"
                ]
                for i, opp in enumerate(opportunities, 1):
                    lines.append(f"  {i}. {opp['name']} ({opp['account_name']})")
                lines.append("Please say the number to select one.")
                return "\n".join(lines)

        except Exception as error:
            return f"Search failed: {error}"

    def _extract_search_term(self, text: str) -> str:
        patterns = [
            r"(?:find|search|look for|show me|list)\s+(?:opportunities?\s+for\s+)?(.+)",
            r"opportunities?\s+for\s+(.+)",
        ]
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                return match.group(1).strip()
        return ""

    async def _handle_selection(self, text: str, session: VoiceSession) -> str:
        numbers = re.findall(r"\b(\d+)\b", text)
        if not numbers:
            return "Please say the number of the opportunity to select."

        _ = int(numbers[0]) - 1
        return (
            "Selection requires a recent search. "
            "Please search first, then select by number."
        )

    async def _handle_amount_update(self, text: str, session: VoiceSession) -> str:
        if not session.selected_opportunity_id:
            return "No opportunity selected. Please search and select one first."

        # Extract amount
        amount = self._extract_amount(text)
        if amount is None:
            return "What amount would you like to set?"

        session_id = await self._ensure_backend_session(session)

        assert self._client is not None
        try:
            response = await self._client.post(
                f"/v1/sessions/{session_id}/actions/prepare",
                headers={"Idempotency-Key": f"voice-amount-{session_id}-{amount}"},
                json={
                    "name": session.selected_opportunity_name or "Opportunity",
                    "account_id": "voice-session",
                    "account_name": "Voice Session",
                    "amount": str(amount),
                    "close_date": "2027-12-31",
                    "stage_name": "Qualification",
                },
            )
            response.raise_for_status()
            data = response.json()
            session.pending_action_id = UUID(data["action_id"])
            session.pending_action_type = "amount_update"
            session.pending_amount = amount
            session.previous_amount = Decimal(data["confirmation_summary"]["amount"])

            return (
                f"Prepared amount change to {amount}. Previous amount was "
                f"{session.previous_amount}. Please confirm or cancel."
            )
        except Exception as error:
            return f"Failed to prepare amount change: {error}"

    def _extract_amount(self, text: str) -> Decimal | None:
        # Match patterns like "25000", "25,000", "twenty five thousand", etc.
        number_match = re.search(r"(\d[\d,]*)", text)
        if number_match:
            try:
                return Decimal(number_match.group(1).replace(",", ""))
            except InvalidOperation:
                pass

        # Word to number for common amounts
        word_amounts = {
            "thousand": 1000,
            "million": 1000000,
        }
        for word, mult in word_amounts.items():
            if word in text:
                before_text = text.split(word)[0].strip()
                before = before_text.split()[-1] if before_text else "1"
                try:
                    return Decimal(before) * mult
                except InvalidOperation:
                    pass
        return None

    async def _handle_creation(self, text: str, session: VoiceSession) -> str:
        session_id = await self._ensure_backend_session(session)

        assert self._client is not None
        try:
            response = await self._client.post(
                f"/v1/sessions/{session_id}/actions/prepare",
                headers={"Idempotency-Key": f"voice-create-{session_id}"},
                json={
                    "name": "Voice Created Opportunity",
                    "account_id": "voice-session",
                    "account_name": "Voice Session",
                    "amount": "10000",
                    "close_date": "2027-12-31",
                    "stage_name": "Prospecting",
                },
            )
            response.raise_for_status()
            data = response.json()
            session.pending_action_id = UUID(data["action_id"])
            session.pending_action_type = "create"
            session.pending_amount = Decimal("10000")

            return "Prepared new opportunity creation. Please confirm or cancel."
        except Exception as error:
            return f"Failed to prepare creation: {error}"

    async def _confirm_action(self, session: VoiceSession) -> str:
        if not session.pending_action_id:
            return "No pending action to confirm."

        assert self._client is not None
        try:
            response = await self._client.post(
                f"/v1/actions/{session.pending_action_id}/confirm"
            )
            response.raise_for_status()
            data = response.json()
            crm_record_id = data.get("crm_record_id", "unknown")

            session.pending_action_id = None
            session.pending_action_type = None
            session.pending_amount = None
            session.previous_amount = None

            return f"Action confirmed. CRM record: {crm_record_id}."
        except Exception as error:
            return f"Confirmation failed: {error}"

    async def _cancel_action(self, session: VoiceSession) -> str:
        if not session.pending_action_id:
            return "No pending action to cancel."

        assert self._client is not None
        try:
            response = await self._client.post(
                f"/v1/actions/{session.pending_action_id}/cancel"
            )
            response.raise_for_status()

            session.pending_action_id = None
            session.pending_action_type = None
            session.pending_amount = None
            session.previous_amount = None

            return "Action canceled."
        except Exception as error:
            return f"Cancellation failed: {error}"


async def main() -> None:
    """Demo entry point."""
    async with VoiceOrchestrator("http://localhost:8000") as orchestrator:
        # Create a simple test WAV
        import io
        import tempfile
        import wave
        from pathlib import Path

        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(b"\x00\x00" * 16000)

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            f.write(buffer.getvalue())
            audio_path = f.name

        try:
            audio = await orchestrator.process_audio(audio_path, "demo-session")
            print(f"Generated {len(audio)} bytes of audio")
        finally:
            Path(audio_path).unlink(missing_ok=True)


if __name__ == "__main__":
    asyncio.run(main())
