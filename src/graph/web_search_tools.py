"""Web search for the act agent: Tavily for results, summarized by a small model.

Was DuckDuckGo scraped via blood-browser; DuckDuckGo's anti-bot wall made that
unreliable (see git history for the old implementation). Tavily is a paid
search API (free tier: 1000 credits/month, 1 credit per basic-depth search),
so this is a plain HTTP call, not something to shell out to.
"""
import requests
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI

from config import settings

DEFAULT_MAX_RESULTS = 6
TAVILY_TIMEOUT_SECONDS = 20

SUMMARY_MODEL = "gemini-3.5-flash-lite"

SUMMARY_PROMPT = """You are answering a question using web search results. Write a short, direct answer in plain text, the way you would say it out loud: no markdown, no bullet points.

After the answer, on a new line, write "Sources: " followed by the URLs you actually used, comma separated.

If the results don't actually answer the question, say so plainly instead of guessing.
"""


# ---------------------------------------------------------------- leaf: search

def search_tavily(query: str, max_results: int = DEFAULT_MAX_RESULTS) -> list[dict]:
    """Searches the web via the Tavily API and returns title, url, and snippet per result.

    Raises RuntimeError on a network failure, a timeout, or a non-2xx response
    (e.g. a missing or exhausted API key).
    """
    try:
        response = requests.post(
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {settings.tavily_api_key}"},
            json={"query": query, "max_results": max_results},
            timeout=TAVILY_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except requests.RequestException as e:
        raise RuntimeError(f"Tavily search failed: {e}")

    data = response.json()
    return [
        {"title": result["title"], "url": result["url"], "snippet": result["content"]}
        for result in data.get("results", [])
    ]


# ---------------------------------------------------------------- dependent: summarizing

summary_llm = ChatGoogleGenerativeAI(
    model=SUMMARY_MODEL,
    api_key=settings.gemini_api_key,
    thinking_level="medium",
    timeout=60, 
    # max_retries=1,
)


def build_summary_input(query: str, results: list[dict]) -> str:
    """The question plus one line per result, for the summarizing model."""
    lines = [f"Question: {query}", ""]
    for result in results:
        lines.append(f"- {result['title']} ({result['url']}): {result['snippet']}")
    return "\n".join(lines)


def summarize_with_sources(query: str, results: list[dict]) -> str:
    """A short spoken-style answer plus the sources it drew from."""
    content = build_summary_input(query, results)
    response = summary_llm.invoke([
        SystemMessage(content=SUMMARY_PROMPT),
        HumanMessage(content=content),
    ])
    return response.text


# ---------------------------------------------------------------- dependent: the tool

@tool
def web_search(query: str) -> str:
    """Searches the web and returns a short spoken-style answer with its sources.

    query: what to search for, in plain words.
    """
    try:
        results = search_tavily(query)
    except RuntimeError as e:
        return f"Web search failed: {e}"
    if not results:
        return "No results found."
    return summarize_with_sources(query, results)
