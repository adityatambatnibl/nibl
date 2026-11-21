// Live updates (STOMP over WebSocket) - ONE shared connection for the whole app.
//
// Several parts of a screen (the bell in the top bar and the page itself) call connect()
// at the same moment. The old version created a second client while the first was still
// connecting, so the first one's subscriptions failed ("There is no underlying STOMP
// connection") and live updates silently stopped. Now:
//   * only one client is ever created;
//   * connect() callbacks wait until it is connected;
//   * every subscription is remembered and made again after a reconnect.
import { Client } from '@stomp/stompjs';

class WebSocketService {
  constructor() {
    this.client = null;
    this.connected = false;
    this.waiting = [];                 // connect() callbacks waiting for the connection
    this.handlers = new Map();         // topic -> Set(callback)
    this.subscriptions = new Map();    // topic -> STOMP subscription
  }

  connect(onConnected) {
    if (onConnected) {
      if (this.connected) onConnected();
      else this.waiting.push(onConnected);
    }
    if (this.client) return;           // already connected or connecting

    this.client = new Client({
      brokerURL: `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}/ticketing/ws-ticketing`,
      reconnectDelay: 5000,
      onConnect: () => {
        this.connected = true;
        this.subscriptions.clear();
        for (const topic of this.handlers.keys()) this._stompSubscribe(topic);
        const callbacks = this.waiting;
        this.waiting = [];
        callbacks.forEach((cb) => { try { cb(); } catch (e) { console.error('[live updates]', e); } });
      },
      onWebSocketClose: () => {
        this.connected = false;
        this.subscriptions.clear();
      },
      onStompError: (frame) => console.error('[live updates] broker error:', frame.headers['message']),
    });
    this.client.activate();
  }

  _stompSubscribe(topic) {
    if (!this.connected || this.subscriptions.has(topic)) return;
    try {
      const sub = this.client.subscribe(topic, (message) => {
        let data;
        try { data = JSON.parse(message.body); } catch { return; }
        for (const cb of this.handlers.get(topic) || []) {
          try { cb(data); } catch (e) { console.error('[live updates]', e); }
        }
      });
      this.subscriptions.set(topic, sub);
    } catch {
      // not connected after all - it is subscribed again on the next onConnect
    }
  }

  subscribe(topic, callback) {
    if (!this.handlers.has(topic)) this.handlers.set(topic, new Set());
    this.handlers.get(topic).add(callback);
    this._stompSubscribe(topic);
  }

  /** Stop listening. With a callback only that one stops; without, every listener of the topic. */
  unsubscribe(topic, callback) {
    const set = this.handlers.get(topic);
    if (set && callback) set.delete(callback);
    if (!set || !callback || set.size === 0) {
      this.handlers.delete(topic);
      const sub = this.subscriptions.get(topic);
      if (sub) { try { sub.unsubscribe(); } catch { /* connection already gone */ } }
      this.subscriptions.delete(topic);
    }
  }

  disconnect() {
    if (this.client) this.client.deactivate();
    this.client = null;
    this.connected = false;
    this.subscriptions.clear();
  }
}

export const wsService = new WebSocketService();
