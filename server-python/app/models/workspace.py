from bson import ObjectId

# Part 1 has one implicit research library. Documents and chunks still carry a workspace_id so that workspaces,
# ownership and per-workspace retrieval can be added later without a data migration.
DEFAULT_WORKSPACE_ID = ObjectId("6a0000000000000000000001")
DEFAULT_WORKSPACE_NAME = "My Research Library"
