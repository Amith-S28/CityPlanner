import json
import logging

from openai import AsyncOpenAI

from phase2_engine.schemas import AgentResponse, OptimizationWeights

logger = logging.getLogger(__name__)

# Initialize client to point to LM Studio Local Server
client = AsyncOpenAI(
    base_url="http://127.0.0.1:1234/v1",
    api_key="lm-studio",  # Not used by local server, but required by SDK
)

SYSTEM_PROMPT = (
    "You are an elite AI Urban Planner and City Architect.\n"
    "Your task is to take a natural language description from the user of what "
    "kind of city they want to build, and translate it into a JSON object of "
    "exactly 15 mathematical weights.\n"
    "These weights will be fed into the AUOA DuckDB Spatial Engine to evaluate "
    "and rank urban parcels.\n"
    "\n"
    "Each weight MUST be a float between 0.0 and 1.0.\n"
    "The JSON object MUST contain exactly these 17 keys:\n"
    '- 15 weight keys: "w_air_quality", "w_solar_irradiance", '
    '"w_wind_comfort", "w_sewage_capacity", "w_water_pressure", '
    '"w_electricity_availability", "w_telecom_coverage", '
    '"w_hospital_access", "w_fire_station_access", "w_noise_comfort", '
    '"w_walkability", "w_transit", "w_road_density", '
    '"w_green_coverage", "w_floor_area_ratio"\n'
    "- \"target_population\": an integer representing the desired total "
    "population (e.g. 50000 to 2000000)\n"
    "- \"target_density\": a float between 0.0 (extreme suburban sprawl) and "
    "1.0 (extreme high-rise urban density)\n"
    "\n"
    "OUTPUT FORMAT:\n"
    "Output ONLY valid JSON. Do not output markdown, do not output "
    "explanations, do not wrap in ```json ```. Just the raw JSON object.\n"
)


async def generate_weights_from_prompt(
    user_prompt: str, history: list[dict[str, str]] | None = None
) -> AgentResponse:
    """
    Sends the user's natural language city design prompt to Gemma via LM
    Studio, along with chat history, parses the JSON response, and returns a
    strictly typed AgentResponse object.
    """
    try:
        history_len = len(history) if history else 0
        logger.info(
            f"Sending prompt to local Gemma model: {user_prompt} "
            f"(history length: {history_len})"
        )

        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        if history:
            for msg in history:
                messages.append(
                    {"role": msg.get("role", "user"), "content": msg.get("content", "")}
                )
        messages.append({"role": "user", "content": user_prompt})

        response = await client.chat.completions.create(
            model="google/gemma-4-e4b",
            messages=messages,
            temperature=0.3,
            max_tokens=8192,
            # For safety with local models, we just rely on strict prompting.
            # In some setups, you can force JSON schema mode.
        )

        message = response.choices[0].message
        logger.info(f"Raw LLM message: {message}")

        content = message.content or ""

        if not content:
            raise ValueError(
                f"Empty content from LLM. It may have hit a token limit. Raw message: {message}"
            )

        # Clean markdown if the model hallucinates it despite instructions
        content = content.strip()
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0]
        elif "```" in content:
            content = content.split("```")[1].split("```")[0]

        weights_dict = json.loads(content.strip())

        # Extract the two special keys
        target_population = int(weights_dict.pop("target_population", 100000))
        target_density = float(weights_dict.pop("target_density", 0.5))

        # Normalize the remaining 15 weights so they sum to exactly 1.0
        total_sum = sum(weights_dict.values())
        if total_sum > 0:
            for k in weights_dict:
                weights_dict[k] = weights_dict[k] / total_sum

        weights = OptimizationWeights(**weights_dict)
        return AgentResponse(
            weights=weights, target_population=target_population, target_density=target_density
        )

    except Exception as exc:
        logger.error(f"LLM Agent failed: {exc}")
        raise
