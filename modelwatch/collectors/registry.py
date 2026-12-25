from __future__ import annotations

from modelwatch.domain import SourceSpec


SOURCES: tuple[SourceSpec, ...] = (
    SourceSpec("openai-changelog", "openai", "OpenAI API changelog", "changelog", "https://developers.openai.com/api/docs/changelog", "openai"),
    SourceSpec("anthropic-changelog", "anthropic", "Claude Platform release notes", "changelog", "https://platform.claude.com/docs/en/release-notes/overview", "anthropic"),
    SourceSpec("google-changelog", "google", "Gemini API release notes", "changelog", "https://ai.google.dev/gemini-api/docs/changelog", "google"),
    SourceSpec("mistral-changelog", "mistral", "Mistral changelog", "changelog", "https://docs.mistral.ai/resources/changelogs", "mistral"),
    SourceSpec("cohere-changelog", "cohere", "Cohere release notes", "changelog", "https://docs.cohere.com/changelog.rss", "cohere"),
    SourceSpec("meta-huggingface", "meta", "Meta Llama official Hugging Face org", "models_api", "https://huggingface.co/api/models?author=meta-llama&sort=createdAt&direction=-1&limit=100&full=true", "hf_api"),
    SourceSpec("qwen-huggingface", "qwen", "Qwen official Hugging Face org", "models_api", "https://huggingface.co/api/models?author=Qwen&sort=createdAt&direction=-1&limit=100&full=true", "hf_api"),
    SourceSpec("deepseek-huggingface", "deepseek", "DeepSeek official Hugging Face org", "models_api", "https://huggingface.co/api/models?author=deepseek-ai&sort=createdAt&direction=-1&limit=100&full=true", "hf_api"),
    SourceSpec("black-forest-labs-huggingface", "black-forest-labs", "Black Forest Labs official Hugging Face org", "models_api", "https://huggingface.co/api/models?author=black-forest-labs&sort=createdAt&direction=-1&limit=100&full=true", "hf_api"),
    SourceSpec("stability-huggingface", "stability-ai", "Stability AI official Hugging Face org", "models_api", "https://huggingface.co/api/models?author=stabilityai&sort=createdAt&direction=-1&limit=100&full=true", "hf_api"),
    SourceSpec("openai-models-api", "openai", "OpenAI models API", "models_api", "https://api.openai.com/v1/models", "openai_api", "OPENAI_API_KEY", "bearer"),
    SourceSpec("google-models-api", "google", "Gemini models API", "models_api", "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000", "google_api", "GOOGLE_API_KEY", "query_key"),
    SourceSpec("mistral-models-api", "mistral", "Mistral models API", "models_api", "https://api.mistral.ai/v1/models", "mistral_api", "MISTRAL_API_KEY", "bearer"),
    SourceSpec("xai-models-api", "xai", "xAI models API", "models_api", "https://api.x.ai/v1/models", "xai_api", "XAI_API_KEY", "bearer"),
    SourceSpec("cohere-models-api", "cohere", "Cohere models API", "models_api", "https://api.cohere.com/v1/models?page_size=1000", "cohere_api", "COHERE_API_KEY", "bearer"),
)


def all_sources() -> list[SourceSpec]:
    return list(SOURCES)
