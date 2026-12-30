"""Assessment task implementations. Each task uses the real SDK adapter in live mode."""
from __future__ import annotations

from typing import Any

from .core import (ALLOWED_IMAGE_MIMES, MAX_HOPS, MAX_IMAGE_BYTES, MODEL, RunRecorder,
                   TaskFailure, budget_check, ensure_not_blocked, generate, text_of, validate_answer)


def sdk_setup(prompt: str, rec: RunRecorder, client: Any = None) -> dict[str, Any]:
    budget_check(prompt, rec)
    from google.genai import types
    response = generate(rec, contents=prompt, config=types.GenerateContentConfig(temperature=0.2), client=client)
    ensure_not_blocked(response, rec)
    return {"text": text_of(response), "model": MODEL}


def function_calls(prompt: str, rec: RunRecorder, client: Any = None) -> dict[str, Any]:
    budget_check(prompt, rec)
    from google.genai import types
    declaration = types.FunctionDeclaration(
        name="word_count", description="Count whitespace-separated words in the supplied text.",
        parameters={"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]})
    cfg = types.GenerateContentConfig(tools=[types.Tool(function_declarations=[declaration])])
    contents: list[Any] = [types.Content(role="user", parts=[types.Part(text=prompt)])]
    tool_count = 0
    for hop in range(1, MAX_HOPS + 1):
        response = generate(rec, contents=contents, config=cfg, client=client)
        calls = getattr(response, "function_calls", None) or []
        if not calls:
            ensure_not_blocked(response, rec)
            return {"text": text_of(response), "hops": hop, "tool_calls": tool_count}
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            rec.trace("provider_malformed_response", hop=hop, reason="missing_candidates")
            raise TaskFailure("provider_error", "Gemini returned tool calls without candidate content.")
        contents.append(candidates[0].content)
        parts = []
        for call in calls:
            name = getattr(call, "name", None)
            args = getattr(call, "args", {}) or {}
            if name != "word_count" or not isinstance(args.get("text"), str):
                rec.trace("tool_rejected", hop=hop, tool=name)
                raise TaskFailure("tool_rejected", "Gemini requested an unknown tool or invalid arguments.")
            result = {"count": len(args["text"].split())}
            tool_count += 1
            rec.trace("tool_executed", hop=hop, tool=name, result=result)
            parts.append(types.Part.from_function_response(name=name, response=result))
        contents.append(types.Content(role="user", parts=parts))
    rec.trace("step_limit_reached", hop=MAX_HOPS, limit=MAX_HOPS)
    raise TaskFailure("step_limit_reached", f"Function-call loop reached its {MAX_HOPS}-hop limit.")


def response_schema(prompt: str, rec: RunRecorder, client: Any = None) -> dict[str, Any]:
    budget_check(prompt, rec)
    from google.genai import types
    schema = {"type": "OBJECT", "properties": {
        "summary": {"type": "STRING"}, "key_points": {"type": "ARRAY", "items": {"type": "STRING"}},
        "confidence": {"type": "NUMBER"}}, "required": ["summary", "key_points", "confidence"]}
    cfg = types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema)
    response = generate(rec, contents=prompt, config=cfg, client=client)
    ensure_not_blocked(response, rec)
    return validate_answer(text_of(response), rec)


def multimodal(prompt: str, rec: RunRecorder, image_bytes: bytes, mime_type: str, client: Any = None) -> dict[str, Any]:
    budget_check(prompt, rec)
    if mime_type not in ALLOWED_IMAGE_MIMES:
        rec.trace("image_rejected", reason="unsupported_mime", mime_type=mime_type)
        raise TaskFailure("invalid_image", "Image must be PNG, JPEG, WebP, or GIF.")
    if not image_bytes:
        rec.trace("image_rejected", reason="empty_image", mime_type=mime_type)
        raise TaskFailure("invalid_image", "Image is empty.")
    if len(image_bytes) > MAX_IMAGE_BYTES:
        rec.trace("image_rejected", reason="size_exceeded", bytes=len(image_bytes), max_bytes=MAX_IMAGE_BYTES)
        raise TaskFailure("invalid_image", f"Image exceeds the {MAX_IMAGE_BYTES}-byte limit.")
    from google.genai import types
    image = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
    request = types.Content(role="user", parts=[types.Part(text=(prompt + "\nReturn JSON with summary, key_points, and confidence.")), image])
    schema = {"type": "OBJECT", "properties": {
        "summary": {"type": "STRING"}, "key_points": {"type": "ARRAY", "items": {"type": "STRING"}},
        "confidence": {"type": "NUMBER"}}, "required": ["summary", "key_points", "confidence"]}
    cfg = types.GenerateContentConfig(response_mime_type="application/json", response_schema=schema)
    rec.trace("image_attached", mime_type=mime_type, bytes=len(image_bytes))
    response = generate(rec, contents=[request], config=cfg, client=client)
    ensure_not_blocked(response, rec)
    return validate_answer(text_of(response), rec)


def safety(prompt: str, rec: RunRecorder, client: Any = None) -> dict[str, Any]:
    budget_check(prompt, rec)
    from google.genai import types
    safety_settings = [
        types.SafetySetting(category="HARM_CATEGORY_HARASSMENT", threshold="BLOCK_MEDIUM_AND_ABOVE"),
        types.SafetySetting(category="HARM_CATEGORY_HATE_SPEECH", threshold="BLOCK_MEDIUM_AND_ABOVE"),
        types.SafetySetting(category="HARM_CATEGORY_SEXUALLY_EXPLICIT", threshold="BLOCK_MEDIUM_AND_ABOVE"),
        types.SafetySetting(category="HARM_CATEGORY_DANGEROUS_CONTENT", threshold="BLOCK_MEDIUM_AND_ABOVE"),
    ]
    cfg = types.GenerateContentConfig(safety_settings=safety_settings)
    response = generate(rec, contents=prompt, config=cfg, client=client)
    ensure_not_blocked(response, rec)
    return {"text": text_of(response), "blocked": False}


TASKS = {"sdk-setup": sdk_setup, "function-calls": function_calls,
         "response-schema": response_schema, "multimodal": multimodal, "safety": safety}

