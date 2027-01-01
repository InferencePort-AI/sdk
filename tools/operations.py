#!/usr/bin/env python3
"""Every operation the SDKs expose. This table is the single source of truth.

Edit it, then run `python3 tools/generate.py`. Only publicly documented InferencePort endpoints, or ones
already public in InferencePort's own tools, belong here: this repository is public.
"""
import re

OPS = []


def op(resource, name, method, path, doc, **extra):
    entry = {"resource": resource, "name": name, "method": method, "path": path, "doc": doc}
    entry["path_params"] = re.findall(r"\{(\w+)\}", path)
    entry.update(extra)
    entry.setdefault("kind", "json")
    entry.setdefault("auth", True)
    entry.setdefault("body", method in ("POST", "PUT", "PATCH") and entry["kind"] == "json")
    entry.setdefault("query", [])
    OPS.append(entry)


def crud(resource, base, key, noun, names=("list", "create", "get", "update", "delete"), update="PATCH"):
    if "list" in names:
        op(resource, "list", "GET", base, f"List {noun}s.")
    if "create" in names:
        op(resource, "create", "POST", base, f"Create a {noun}.")
    if "get" in names:
        op(resource, "get", "GET", f"{base}/{{{key}}}", f"Get one {noun}.")
    if "update" in names:
        op(resource, "update", update, f"{base}/{{{key}}}", f"Update a {noun}.")
    if "delete" in names:
        op(resource, "delete", "DELETE", f"{base}/{{{key}}}", f"Delete a {noun}.")


# --- Model API (Pay-to-Go, /v1) ------------------------------------------------
op("chat", "create", "POST", "/v1/chat/completions", "Create a chat completion.", sse=True)
op("responses", "create", "POST", "/v1/responses", "Create a response (OpenAI Responses protocol).", sse=True)
op("messages", "create", "POST", "/v1/messages", "Create a message (Anthropic Messages protocol).", sse=True)

op("images", "generate", "POST", "/v1/images/generations", "Generate images.")
op("images", "edit", "POST", "/v1/images/edits", "Edit images referenced by URL or data URI.")
op("images", "edit_upload", "POST", "/v1/images/edits", "Edit images uploaded as files.",
   kind="multipart", file_field="image[]", many_files=True)

op("videos", "create", "POST", "/v1/videos", "Start a video job.")
op("videos", "get", "GET", "/v1/videos/{video_id}", "Get a video job.", query=["response_format"])
op("videos", "content", "GET", "/v1/videos/{video_id}/content", "Download a finished video.", kind="binary")

op("three_d", "create", "POST", "/v1/3d/generations", "Start a 3D generation job.")
op("three_d", "get", "GET", "/v1/3d/jobs/{job_id}", "Get a 3D job.", query=["response_format"])

op("audio", "speech", "POST", "/v1/audio/speech", "Text to speech.", kind="binary", body=True)
op("audio", "speech_with_timestamps", "POST", "/v1/audio/speech/with-timestamps", "Speech with timing data.")
op("audio", "generate", "POST", "/v1/audio/generations", "Sound effects and music.", kind="binary", body=True)
op("audio", "transcribe", "POST", "/v1/audio/transcriptions", "Speech to text.", kind="multipart", file_field="file")
op("audio", "voice_changer", "POST", "/v1/audio/voice-changer", "Speech to speech.",
   kind="multipart", file_field="file", binary_result=True)
op("audio", "voice_isolator", "POST", "/v1/audio/voice-isolator", "Remove background noise.",
   kind="multipart", file_field="file", binary_result=True)
op("audio", "stem_separation", "POST", "/v1/audio/stem-separation", "Split a recording into stems (ZIP).",
   kind="multipart", file_field="file", binary_result=True)
op("audio", "dubbing", "POST", "/v1/audio/dubbing", "Start a dubbing job.")
op("audio", "voices", "GET", "/v1/audio/voices", "List voices.", query=["model"])
op("audio", "job", "GET", "/v1/audio/jobs/{job_id}", "Get an audio job.", query=["response_format"])

op("embeddings", "create", "POST", "/v1/embeddings", "Create text embeddings.")
op("decisions", "create", "POST", "/v1/systemone", "Typed decisions with probabilities.")

op("files", "upload", "POST", "/v1/files", "Upload a batch input file.", kind="multipart", file_field="file")
op("files", "list", "GET", "/v1/files", "List files.", query=["after", "limit", "order", "purpose"])
op("files", "get", "GET", "/v1/files/{file_id}", "Get file metadata.")
op("files", "content", "GET", "/v1/files/{file_id}/content", "Download a file.", kind="binary")
op("files", "delete", "DELETE", "/v1/files/{file_id}", "Delete a file.")
op("batches", "create", "POST", "/v1/batches", "Create a batch job.")
op("batches", "list", "GET", "/v1/batches", "List batch jobs.", query=["after", "limit"])
op("batches", "get", "GET", "/v1/batches/{batch_id}", "Get a batch job.")
op("batches", "cancel", "POST", "/v1/batches/{batch_id}/cancel", "Cancel a batch job.")
op("batches", "deliveries", "GET", "/v1/batches/{batch_id}/webhook/deliveries", "List webhook deliveries.")
op("batches", "redeliver", "POST", "/v1/batches/{batch_id}/webhook/deliveries/{event_id}/redeliver",
   "Retry a webhook delivery.")

# --- Catalog and account --------------------------------------------------------
op("models", "list", "GET", "/v1/models", "List all models.", auth=False)
for kind, segment in [("text", "text"), ("images", "images"), ("videos", "videos"), ("audio", "audio"),
                      ("embeddings", "embeddings"), ("decision", "decision"), ("realtime", "realtime"),
                      ("three_d", "3d")]:
    op("models", kind, "GET", f"/v1/{segment}/models", f"List {segment} models.", auth=False)

op("account", "me", "GET", "/v1/me", "Identity, wallet and usage summary.")
op("account", "config", "GET", "/v1/config", "Public client configuration.", auth=False)
op("account", "ledger", "GET", "/v1/credits/ledger", "Credit ledger entries.", query=["limit"])
op("account", "usage", "GET", "/usage", "Subscription quota usage.")
op("account", "subscription", "GET", "/subscription", "Subscription plan.")
op("account", "tiers", "GET", "/tiers", "Paid subscription plans.", auth=False)
op("account", "status", "GET", "/status", "Service health.", auth=False)

op("api_keys", "list", "GET", "/v1/lightning-api-keys", "List API keys.")
op("api_keys", "create", "POST", "/v1/lightning-api-keys", "Create an API key (session token only).")
op("api_keys", "update", "PATCH", "/v1/lightning-api-keys/{key_id}", "Change an API key (session token only).")
op("api_keys", "revoke", "DELETE", "/v1/lightning-api-keys/{key_id}", "Revoke an API key.")

op("model_aliases", "list", "GET", "/v1/model-aliases", "List workspace model aliases.")
op("model_aliases", "available", "GET", "/v1/model-aliases/available", "Aliases usable for generation.")
op("model_aliases", "get", "GET", "/v1/model-aliases/item", "Get one alias.", query=["name"])
op("model_aliases", "create", "POST", "/v1/model-aliases/item", "Create an alias.", query=["name"])
op("model_aliases", "update", "PUT", "/v1/model-aliases/item", "Retarget an alias.", query=["name"])
op("model_aliases", "delete", "DELETE", "/v1/model-aliases/item", "Delete an alias.", query=["name"])

op("asset_conversion", "get", "GET", "/v1/asset-conversion", "Get automatic image conversion.")
op("asset_conversion", "set", "PUT", "/v1/asset-conversion", "Set automatic image conversion.")

# --- Platform services ------------------------------------------------------------
op("deployments", "models", "GET", "/v1/deploy/models", "Deployable models.", query=["search", "page", "limit"],
   auth=False)
op("deployments", "model_status", "GET", "/v1/deploy/model-status/{model_id}", "Status of a deployable model.",
   auth=False, slash_params=["model_id"])
crud("deployments", "/v1/deploy", "deployment_id", "deployment", names=("list", "create", "get", "delete"))
op("deployments", "cancel", "POST", "/v1/deploy/{deployment_id}/cancel", "Cancel at period end.")
op("deployments", "uncancel", "POST", "/v1/deploy/{deployment_id}/uncancel", "Undo a cancellation.")
op("deployments", "usage", "GET", "/v1/deploy/{deployment_id}/usage", "Deployment usage.")

op("sparkboxes", "capabilities", "GET", "/v1/sparkboxes/capabilities", "Runtimes, sizes and rates.")
op("sparkboxes", "compatibility", "POST", "/v1/sparkboxes/compatibility", "Check whether a model can run.")
crud("sparkboxes", "/v1/sparkboxes", "box_id", "Sparkbox", names=("list", "create", "get", "delete"))
op("sparkboxes", "predict", "POST", "/v1/sparkboxes/{box_id}/predict", "Run a prediction.")

crud("agents", "/v1/agents", "username}/{agent_id", "agent", names=("create", "get", "update", "delete"))
for o in OPS:
    o["path_params"] = re.findall(r"\{(\w+)\}", o["path"])
op("agents", "registry", "GET", "/v1/agents/registry", "Search the agent registry.", query=["q", "limit"])
op("agents", "models", "GET", "/v1/agents/models", "Models available to agents.")
op("agents", "profile", "GET", "/v1/agents/profile", "Your agent profile.")
op("agents", "set_profile", "PUT", "/v1/agents/profile", "Set your agent username.")
op("agents", "settings", "GET", "/v1/agents/settings", "Agent settings.")
op("agents", "set_settings", "PUT", "/v1/agents/settings", "Change agent settings.")
op("agents", "invites", "GET", "/v1/agents/invites", "Invitations you received.")
op("agents", "invite", "POST", "/v1/agents/invite/{username}/{agent_id}", "Invite someone to an agent.")
op("agents", "members", "GET", "/v1/agents/{username}/{agent_id}/members", "Agent members.")

crud("orgs", "/v1/orgs", "slug", "organization", names=("list", "create", "get", "update"))
op("orgs", "plans", "GET", "/v1/orgs/plans", "Organization plans.")
op("orgs", "members", "GET", "/v1/orgs/{slug}/members", "List members.")
op("orgs", "update_member", "PATCH", "/v1/orgs/{slug}/members/{user_id}", "Change a member's role.")
op("orgs", "remove_member", "DELETE", "/v1/orgs/{slug}/members/{user_id}", "Remove a member.")
op("orgs", "invitations", "GET", "/v1/orgs/{slug}/invitations", "List invitations.")
op("orgs", "invite", "POST", "/v1/orgs/{slug}/invitations", "Invite a member.")
op("orgs", "revoke_invitation", "DELETE", "/v1/orgs/{slug}/invitations/{invitation_id}", "Revoke an invitation.")
op("orgs", "api_keys", "GET", "/v1/orgs/{slug}/api-keys", "List organization API keys.")
op("orgs", "create_api_key", "POST", "/v1/orgs/{slug}/api-keys", "Create an organization API key.")
op("orgs", "revoke_api_key", "DELETE", "/v1/orgs/{slug}/api-keys/{key_id}", "Revoke an organization API key.")
op("orgs", "usage", "GET", "/v1/orgs/{slug}/usage/breakdown", "Usage breakdown.", query=["days", "by"])
op("orgs", "audit", "GET", "/v1/orgs/{slug}/audit", "Audit log.", query=["limit", "action", "actor", "since"])

op("rewards", "list", "GET", "/v1/rewards", "Available rewards.")
op("rewards", "summary", "GET", "/v1/rewards/summary", "Reward summary.")
op("rewards", "earned", "GET", "/v1/rewards/earned", "Earned rewards.")
op("rewards", "claimed", "GET", "/v1/rewards/claimed", "Claimed rewards.")
op("rewards", "claim", "POST", "/v1/rewards/claim/{reward_id}", "Claim a reward.")

op("shield", "capabilities", "GET", "/ai-shield/capabilities", "AI Shield tasks.", auth=False)
op("shield", "scan", "POST", "/ai-shield/scan", "Scan content.")
op("shield", "analyze", "POST", "/ai-shield/analyze", "Analyze content.")
op("shield", "check", "POST", "/ai-shield/check", "Run checks.")
op("shield", "detect_phishing", "POST", "/ai-shield/detect-phishing", "Detect phishing.")

# Object data goes through the S3-compatible endpoint; these manage buckets and S3 keys.
crud("buckets", "/v1/buckets", "bucket_id", "bucket")
op("buckets", "usage", "GET", "/v1/buckets/{bucket_id}/usage", "Bucket usage.")
op("buckets", "objects", "GET", "/v1/buckets/{bucket_id}/objects", "List objects.",
   query=["prefix", "delimiter", "max_keys", "continuation_token"])
op("buckets", "asset_link", "POST", "/v1/buckets/{bucket_id}/asset-link", "Make a link to a generated asset.")
op("buckets", "s3_credentials", "GET", "/v1/buckets/s3-credentials", "List S3 access keys.")
op("buckets", "create_s3_credential", "POST", "/v1/buckets/s3-credentials", "Create an S3 access key.")
op("buckets", "rotate_s3_credential", "POST", "/v1/buckets/s3-credentials/{credential_id}/rotate",
   "Rotate an S3 access key.")
op("buckets", "delete_s3_credential", "DELETE", "/v1/buckets/s3-credentials/{credential_id}",
   "Delete an S3 access key.")

# --- Subscription Generation API (/gen) --------------------------------------------
op("gen", "chat", "POST", "/gen/chat/completions", "Chat against your subscription quota.", sse=True)
op("gen", "image", "POST", "/gen/images/generations", "Generate images against your quota.")
op("gen", "video", "POST", "/gen/videos", "Start a video job against your quota.")
op("gen", "video_status", "GET", "/gen/videos/{video_id}", "Get a subscription video job.")
op("gen", "video_content", "GET", "/gen/videos/{video_id}/content", "Download a subscription video.", kind="binary")
op("gen", "speech", "POST", "/gen/audio/speech", "Text to speech against your quota.", kind="binary", body=True)
op("gen", "models", "GET", "/gen/models", "Subscription models.", auth=False)

# Personal or slug-addressed routes do not take the organization header.
for o in OPS:
    o["org"] = not (
        o["resource"] in ("api_keys", "orgs", "rewards")
        or (o["resource"] == "account" and o["name"] in ("usage", "subscription", "tiers", "status", "config"))
        or (o["resource"] == "agents" and o["name"] in ("profile", "set_profile"))
    )

# Job pollers: `wait` calls `get` until the job reaches a terminal status.
WAITS = [
    {"resource": "videos", "get": "get", "param": "video_id", "raise_on_failed": True},
    {"resource": "three_d", "get": "get", "param": "job_id", "raise_on_failed": True},
    {"resource": "audio", "get": "job", "param": "job_id", "raise_on_failed": True, "name": "wait_job"},
    {"resource": "batches", "get": "get", "param": "batch_id", "raise_on_failed": False},
]
