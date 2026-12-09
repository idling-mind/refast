"""Focused routing helpers extracted from :mod:`refast.router`."""

from refast.routing.callbacks import (
    _filter_callback_kwargs,
    _filter_client_data,
    _filter_error_handler_kwargs,
    _get_type_adapter,
    _invoke_callable,
    _invoke_callback_callable,
    _invoke_error_handler,
    get_cached_type_adapter,
    validate_with_cached_adapter,
)
from refast.routing.uploads import (
    _UNSAFE_CONTENT_TYPES,
    _UPLOAD_CHUNK_SIZE,
    _UUID_RE,
    UploadLimitError,
    build_content_disposition,
    handle_file_download,
    handle_file_upload,
    read_upload_stream,
    rollback_uploaded_files,
    sanitize_upload_content_type,
    sanitize_upload_filename,
)
from refast.routing.websocket import (
    _DEFAULT_WS_RATE_BURST,
    _DEFAULT_WS_RATE_PER_SEC,
    _TokenBucket,
    cancel_pending_tasks,
    check_websocket_handshake,
    is_websocket_origin_allowed,
    run_websocket_message_loop,
    safe_send_json,
)

__all__ = [
    # Callbacks
    "_filter_callback_kwargs",
    "_filter_client_data",
    "_filter_error_handler_kwargs",
    "_get_type_adapter",
    "_invoke_callable",
    "_invoke_callback_callable",
    "_invoke_error_handler",
    "get_cached_type_adapter",
    "validate_with_cached_adapter",
    # Uploads
    "_UNSAFE_CONTENT_TYPES",
    "_UPLOAD_CHUNK_SIZE",
    "_UUID_RE",
    "UploadLimitError",
    "build_content_disposition",
    "handle_file_download",
    "handle_file_upload",
    "read_upload_stream",
    "rollback_uploaded_files",
    "sanitize_upload_content_type",
    "sanitize_upload_filename",
    # WebSocket
    "_DEFAULT_WS_RATE_BURST",
    "_DEFAULT_WS_RATE_PER_SEC",
    "_TokenBucket",
    "cancel_pending_tasks",
    "check_websocket_handshake",
    "is_websocket_origin_allowed",
    "run_websocket_message_loop",
    "safe_send_json",
]
