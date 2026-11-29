from google.genai import types

from app.core.clock import vntime_now
from app.agents.chat.prompts import load_chat_prompt


class GeminiChatCapabilities:
    async def read_message_image(self, mime_type, data):
        self.ensure_ready()
        response = await self._generate(
            [
                types.Content(
                    role="user", parts=[types.Part.from_bytes(data=data, mime_type=mime_type)]
                )
            ],
            types.GenerateContentConfig(
                system_instruction=load_chat_prompt("image_transcription"),
                max_output_tokens=2500,
                temperature=0,
            ),
        )
        return self._visible_text(response)[:4000]

    async def search_public_web(self, query):
        self.ensure_ready()
        response = await self._generate(
            query,
            types.GenerateContentConfig(
                system_instruction=load_chat_prompt(
                    "web_verification", current_date=vntime_now().date().isoformat()
                ),
                tools=[types.Tool(google_search=types.GoogleSearch())],
                max_output_tokens=3000,
                temperature=0,
            ),
            retry_codes={500, 502, 503, 504},
        )
        metadata = response.candidates[0].grounding_metadata
        if metadata is None:
            return {"sources": [], "summary": ""}
        chunks = metadata.grounding_chunks or []
        supports = [
            support
            for support in metadata.grounding_supports or []
            if support.segment and support.segment.text and support.grounding_chunk_indices
        ]
        used = {index for support in supports for index in support.grounding_chunk_indices}
        sources = [
            {"title": chunk.web.title, "url": chunk.web.uri}
            for index, chunk in enumerate(chunks)
            if index in used and chunk.web and chunk.web.uri
        ]
        return {
            "sources": sources,
            "summary": "\n".join(support.segment.text for support in supports),
            "search_entry_point": metadata.search_entry_point.rendered_content
            if metadata.search_entry_point
            else "",
        }

    @staticmethod
    def _visible_text(response):
        return "".join(
            part.text
            for part in response.candidates[0].content.parts or []
            if part.text and not part.thought
        )
