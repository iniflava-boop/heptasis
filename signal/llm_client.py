"""
utils/llm_client.py
OpenRouter wrapper — kompatibel dengan OpenAI SDK
FIX: tambahkan timeout agar tidak hang indefinitely
"""

from openai import AsyncOpenAI
from config.settings import settings
from utils.logger import log

_client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=settings.openrouter_key,
    timeout=30.0,          # FIX: 30 detik timeout — cegah hang indefinitely
    max_retries=2,
    default_headers={
        "HTTP-Referer": "https://github.com/crypto-ai-agent",
        "X-Title": "Crypto AI Agent",
    },
)


async def ask_llm(system_prompt: str, user_prompt: str, max_tokens: int = 1000) -> str:
    """
    Kirim prompt ke OpenRouter. Return string kosong jika gagal.
    Timeout 30 detik, retry 2x (built-in di openai SDK).
    """
    try:
        resp = await _client.chat.completions.create(
            model=settings.openrouter_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_prompt},
            ],
            max_tokens=max_tokens,
            temperature=0.3,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        log.error(f"LLM error [{settings.openrouter_model}]: {e}")
        return ""
