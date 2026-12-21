export class BrowserControlError extends Error {
  constructor(message: string, errorOptions?: ErrorOptions) {
    super(message, errorOptions);
    this.name = "BrowserControlError";
  }
}

export class ConnectionFailureError extends BrowserControlError {
  constructor(message: string, errorOptions?: ErrorOptions) {
    super(message, errorOptions);
    this.name = "ConnectionFailureError";
  }
}

export class RequestTimeoutError extends BrowserControlError {
  constructor(message: string) {
    super(message);
    this.name = "RequestTimeoutError";
  }
}

export class ServerResponseError extends BrowserControlError {
  readonly code: string;
  readonly serverMessage: string;

  constructor(code: string, serverMessage: string) {
    super(`${code}: ${serverMessage}`);
    this.name = "ServerResponseError";
    this.code = code;
    this.serverMessage = serverMessage;
  }
}

export class ServerStartupError extends BrowserControlError {
  constructor(message: string, errorOptions?: ErrorOptions) {
    super(message, errorOptions);
    this.name = "ServerStartupError";
  }
}

export class ProtocolError extends BrowserControlError {
  constructor(message: string, errorOptions?: ErrorOptions) {
    super(message, errorOptions);
    this.name = "ProtocolError";
  }
}
