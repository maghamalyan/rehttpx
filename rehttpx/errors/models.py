from typing import Optional, Dict

from pydantic import BaseModel, HttpUrl


class SimpleRequest(BaseModel):
    """Simplified request model for error handling."""

    method: str
    url: HttpUrl


class SimpleResponse(BaseModel):
    """Simplified response model for error handling."""

    status_code: int
    content: Optional[bytes] = None
    headers: Dict[str, str] = {}
    request: Optional[SimpleRequest] = None

    model_config = {
        "extra": "allow",  # Allow extra fields
    }

    @property
    def is_success(self) -> bool:
        """Check if response status indicates success (2xx range)."""
        return 200 <= self.status_code < 300

    @property
    def is_client_error(self) -> bool:
        """Check if response status indicates a client error (4xx range)."""
        return 400 <= self.status_code < 500

    @property
    def is_server_error(self) -> bool:
        """Check if response status indicates a server error (5xx range)."""
        return 500 <= self.status_code < 600

    @property
    def reason_phrase(self) -> str:
        """Get the reason phrase for the status code."""
        # Define a mapping for all supported status codes
        STATUS_CODES = {
            # 1xx informational
            100: "Continue",
            101: "Switching Protocols",
            102: "Processing",
            103: "Early Hints",
            # 2xx success
            200: "OK",
            201: "Created",
            202: "Accepted",
            203: "Non-Authoritative Information",
            204: "No Content",
            205: "Reset Content",
            206: "Partial Content",
            207: "Multi-Status",
            208: "Already Reported",
            226: "IM Used",
            # 3xx redirection
            300: "Multiple Choices",
            301: "Moved Permanently",
            302: "Found",
            303: "See Other",
            304: "Not Modified",
            305: "Use Proxy",
            307: "Temporary Redirect",
            308: "Permanent Redirect",
            # 4xx client errors
            400: "Bad Request",
            401: "Unauthorized",
            402: "Payment Required",
            403: "Forbidden",
            404: "Not Found",
            405: "Method Not Allowed",
            406: "Not Acceptable",
            407: "Proxy Authentication Required",
            408: "Request Timeout",
            409: "Conflict",
            410: "Gone",
            411: "Length Required",
            412: "Precondition Failed",
            413: "Payload Too Large",
            414: "URI Too Long",
            415: "Unsupported Media Type",
            416: "Range Not Satisfiable",
            417: "Expectation Failed",
            418: "I'm a teapot",
            421: "Misdirected Request",
            422: "Unprocessable Entity",
            423: "Locked",
            424: "Failed Dependency",
            425: "Too Early",
            426: "Upgrade Required",
            428: "Precondition Required",
            429: "Too Many Requests",
            431: "Request Header Fields Too Large",
            451: "Unavailable For Legal Reasons",
            # 5xx server errors
            500: "Internal Server Error",
            501: "Not Implemented",
            502: "Bad Gateway",
            503: "Service Unavailable",
            504: "Gateway Timeout",
            505: "HTTP Version Not Supported",
            506: "Variant Also Negotiates",
            507: "Insufficient Storage",
            508: "Loop Detected",
            510: "Not Extended",
            511: "Network Authentication Required",
        }

        # Return the specific reason phrase if available, otherwise use generic categories
        if self.status_code in STATUS_CODES:
            return STATUS_CODES[self.status_code]
        else:
            # For uncommon status codes, provide a generic phrase
            if 100 <= self.status_code < 200:
                return "Informational"
            elif 200 <= self.status_code < 300:
                return "Success"
            elif 300 <= self.status_code < 400:
                return "Redirection"
            elif 400 <= self.status_code < 500:
                return "Client Error"
            elif 500 <= self.status_code < 600:
                return "Server Error"
            else:
                return "Unknown Status"
