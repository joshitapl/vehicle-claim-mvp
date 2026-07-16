"""
Wraps Gemini Vision (google-generativeai) to analyze an uploaded vehicle
image and return a structured list of damaged parts + severities +
an overall confidence score. We ask Gemini to respond in strict JSON so we
don't need any extra ML model or parsing heuristics — "use existing AI APIs
instead of training models".
"""
import json
import re
import google.generativeai as genai
from config import Config

genai.configure(api_key=Config.GEMINI_API_KEY)

MODEL_NAME = "gemini-3.5-flash"# fast + cheap, good enough for vision classification

PROMPT = """
You are an expert vehicle damage assessor for an insurance company.
Look at the attached vehicle photo and identify all visibly damaged parts.

Respond with ONLY valid JSON (no markdown, no commentary) in exactly this shape:
{
  "vehicle_visible": true,
  "damaged_parts": [
    {
      "part_name": "Front Bumper",
      "severity": "minor|moderate|severe",
      "description": "short description of the damage",
      "confidence": 0-100
    }
  ],
  "overall_confidence": 0-100,
  "notes": "any observations relevant to claim assessment, e.g. image quality issues"
}

Rules:
- part_name must be a common vehicle part (e.g. Front Bumper, Rear Bumper, Windshield,
  Headlight, Taillight, Door, Fender, Hood, Side Mirror, Wheel/Rim, Trunk, Roof, Windows, Undercarriage).
- severity must be exactly one of: minor, moderate, severe.
- If no damage is visible, return an empty damaged_parts array.
- If the image does not clearly show a vehicle, set vehicle_visible to false.
- overall_confidence reflects how confident you are in this entire assessment given image clarity/angle.
"""


class AIServiceError(Exception):
    pass


def _extract_json(text: str) -> dict:
    """Gemini sometimes wraps JSON in ```json fences despite instructions — strip them."""
    cleaned = re.sub(r"^```(json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        raise AIServiceError("Gemini did not return parseable JSON")
    return json.loads(match.group(0))


def analyze_damage(image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
    """
    Sends the image to Gemini Vision and returns the parsed assessment dict.
    Raises AIServiceError on any failure so the caller can mark the claim as ERROR
    instead of silently guessing.
    """
    if not Config.GEMINI_API_KEY:
        raise AIServiceError("GEMINI_API_KEY is not configured")

    try:
        model = genai.GenerativeModel(MODEL_NAME)
        response = model.generate_content(
            [
                PROMPT,
                {"mime_type": mime_type, "data": image_bytes},
            ],
            generation_config={"temperature": 0.2},
        )
        return _extract_json(response.text)
    except AIServiceError:
        raise
    except Exception as exc:  # network/API errors from the Gemini SDK
        raise AIServiceError(f"Gemini Vision request failed: {exc}") from exc
