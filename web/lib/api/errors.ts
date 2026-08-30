export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string;
  readonly retryable: boolean;
  readonly fieldErrors?: Record<string, string>;

  constructor(
    status: number,
    code: string,
    message: string,
    requestId?: string,
    retryable = false,
    fieldErrors?: Record<string, string>,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.retryable = retryable;
    this.fieldErrors = fieldErrors;
  }
}

const RETRYABLE_STATUS = new Set([408, 425, 429, 500, 502, 503, 504]);

export function isRetryableStatus(status: number): boolean {
  return status === 0 || RETRYABLE_STATUS.has(status);
}

interface ProblemJson {
  title?: string;
  detail?: string;
  code?: string;
  status?: number;
  request_id?: string;
  errors?: Record<string, string>;
}

export function mapApiError(
  status: number,
  body: unknown,
  requestId?: string,
): ApiError {
  const p = (body && typeof body === "object" ? body : {}) as ProblemJson;
  const code = p.code ?? statusCodeToCode(status);
  const message = p.title ?? p.detail ?? defaultMessage(status);
  const fieldErrors = p.errors && Object.keys(p.errors).length ? p.errors : undefined;
  return new ApiError(
    status,
    code,
    message,
    p.request_id ?? requestId,
    isRetryableStatus(status),
    fieldErrors,
  );
}

function statusCodeToCode(status: number): string {
  switch (status) {
    case 0:
      return "NETWORK_ERROR";
    case 401:
      return "UNAUTHORIZED";
    case 403:
      return "FORBIDDEN";
    case 404:
      return "NOT_FOUND";
    case 409:
      return "CONFLICT";
    case 422:
      return "VALIDATION_ERROR";
    case 429:
      return "RATE_LIMITED";
    default:
      return status >= 500 ? "SERVER_ERROR" : "HTTP_ERROR";
  }
}

function defaultMessage(status: number): string {
  switch (status) {
    case 0:
      return "Network error";
    case 401:
      return "Your session has expired.";
    case 403:
      return "You don't have permission to do this.";
    case 404:
      return "Not found.";
    case 409:
      return "That changed while you were working on it.";
    case 429:
      return "Too many requests. Try again shortly.";
    default:
      return status >= 500 ? "The server hit a problem." : "Something went wrong.";
  }
}

export function isApiError(err: unknown): err is ApiError {
  return err instanceof ApiError;
}
