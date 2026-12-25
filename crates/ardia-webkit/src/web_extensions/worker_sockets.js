(() => {
  class RefusedWebSocket extends EventTarget {
    static CONNECTING = 0;
    static OPEN = 1;
    static CLOSING = 2;
    static CLOSED = 3;
    CONNECTING = 0;
    OPEN = 1;
    CLOSING = 2;
    CLOSED = 3;
    readyState = 0;
    bufferedAmount = 0;
    extensions = "";
    protocol = "";
    binaryType = "blob";
    onopen = null;
    onmessage = null;
    onerror = null;
    onclose = null;
    constructor(address) {
      super();
      this.url = new URL(address, location.href).href;
      setTimeout(() => {
        this.readyState = 3;
        for (const event of [new Event("error"), new CloseEvent("close", { code: 1006 })]) {
          this[`on${event.type}`]?.(event);
          this.dispatchEvent(event);
        }
      });
    }
    send() {}
    close() {}
  }
  globalThis.WebSocket = RefusedWebSocket;
})();
