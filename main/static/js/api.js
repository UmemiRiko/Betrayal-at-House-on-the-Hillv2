export function newId() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
}

export class GameAPI extends EventTarget {
  constructor() {
    super(); this.packet = null; this.catalog = null; this.csrf = null;
    this.online = false; this.busy = false; this.source = null;
    this.pending = null;
    try { this.pending = JSON.parse(sessionStorage.getItem('house-pending') || 'null'); } catch {}
  }
  fire(name, detail) { this.dispatchEvent(new CustomEvent(name, {detail})); }
  accept(packet) {
    if (packet.csrf_token) this.csrf = packet.csrf_token;
    if (!packet.view) return;
    const old = this.packet;
    if (old && old.server_run_id === packet.server_run_id
        && old.game_id === packet.game_id
        && old.view.viewer_player_id === packet.view.viewer_player_id
        && packet.version <= old.version) return;
    this.packet = packet;
    this.fire('state', packet.view);
  }
  async bootstrap() {
    const response = await fetch('/api/bootstrap', {cache:'no-store'});
    if (!response.ok) throw new Error('无法读取桌面，请检查服务器');
    const text = await response.text();
    let data;
    try { data = JSON.parse(text); }
    catch { throw new Error('无法读取桌面：服务器返回内容不完整，请刷新重试'); }
    this.catalog = data.catalog; this.accept(data); this.connect();
    document.addEventListener('visibilitychange', () => { if (!document.hidden) this.connect(); });
  }
  connect() {
    this.source?.close(); this.online = false; this.fire('connection', false);
    this.source = new EventSource('/api/updates');
    this.source.addEventListener('state', event => {
      try { this.accept(JSON.parse(event.data)); this.online = true; this.fire('connection', true); }
      catch { this.fire('error', '同步消息无法读取，请重新连接'); }
    });
    this.source.onerror = () => { this.online = false; this.fire('connection', false); };
  }
  remember(value) {
    this.pending = value;
    try { value ? sessionStorage.setItem('house-pending', JSON.stringify(value)) : sessionStorage.removeItem('house-pending'); } catch {}
    this.fire('pending', Boolean(value));
  }
  action(type, payload = {}, path = '/api/actions') {
    if (this.busy) return Promise.reject(new Error('上一次操作正在保存，请稍候'));
    if (this.pending) return Promise.reject(new Error('有一次结果未确认的操作，请先点击页底重试'));
    return this.send(path, {action_id:newId(), game_id:this.packet.game_id,
      expected_version:this.packet.version, type, payload});
  }
  async send(path, body) {
    if (!this.online) throw new Error('同步连接中断，请等待重连后操作');
    if (this.busy) throw new Error('上一次操作正在保存，请稍候');
    this.busy = true; this.fire('busy', true); this.remember({path, body});
    try {
      return await this.request(path, body, false);
    } finally {
      this.busy = false; this.fire('busy', false);
    }
  }
  async request(path, body, retried) {
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), 20000);
    try {
      const response = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json', 'X-CSRF-Token':this.csrf},
        body:JSON.stringify(body), signal:abort.signal});
      const text = await response.text();
      let data;
      if (text) {
        try { data = JSON.parse(text); }
        catch { throw this.unconfirmed(retried ? '服务器返回了无法解析的响应；操作结果未确认，请点击页底重试' : '服务器返回了无法解析的响应（可能连接被中断），正在自动重试'); }
      } else {
        throw this.unconfirmed(retried ? '服务器没有返回内容；操作结果未确认，请点击页底重试' : '服务器没有返回内容（可能连接被中断），正在自动重试');
      }
      this.accept(data);
      if (!response.ok) {
        if (response.status < 500) this.remember(null);
        throw new Error(data.error || `操作未成功（HTTP ${response.status}）`);
      }
      this.remember(null); return data;
    } catch (error) {
      const transient = error.name === 'AbortError' || error instanceof TypeError || error.unconfirmed;
      // The same action_id makes a retry safe: the server returns the already saved result.
      const irreversible = ['new_game', 'close_room'].includes(body?.type);
      if (transient && !retried && !irreversible) {
        clearTimeout(timer);
        await new Promise(resolve => setTimeout(resolve, 500));
        return this.request(path, body, true);
      }
      if (error.name === 'AbortError' || error instanceof TypeError) {
        throw this.unconfirmed('未能确认保存结果，请点击页底重试；不会重复抽牌或掷骰');
      }
      throw error;
    } finally { clearTimeout(timer); }
  }
  unconfirmed(message) {
    // Keep the request id so retrying is idempotent; the server may already have saved it.
    const error = new Error(message);
    error.unconfirmed = true;
    return error;
  }
  retry() { if (this.pending) return this.send(this.pending.path, this.pending.body); return Promise.resolve(); }
}
