"""Create a GitHub label only when it is missing."""

from urllib.parse import quote

from _state import Refused


def ensure_label(api, repo, name):
    labels = f"repos/{repo}/labels"
    endpoint = f"{labels}/{quote(name, safe='')}"
    try:
        api(endpoint)
        return
    except Refused as error:
        if not str(error).endswith("(HTTP 404)"):
            raise

    try:
        api("--method", "POST", labels, "-f", f"name={name}", "-f", "color=ededed")
    except Refused as error:
        if not str(error).endswith("(HTTP 422)"):
            raise
        # Another publisher may have created it between the GET and POST.
        try:
            api(endpoint)
        except Refused as lookup_error:
            if str(lookup_error).endswith("(HTTP 404)"):
                raise error from None
            raise
