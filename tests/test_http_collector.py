from modelwatch.collectors.http import merge_url_params


def test_auth_query_is_merged_without_dropping_source_filters():
    url = merge_url_params("https://example.test/models?author=Qwen&limit=100", {"key": "secret"})
    assert url.params["author"] == "Qwen"
    assert url.params["limit"] == "100"
    assert url.params["key"] == "secret"
