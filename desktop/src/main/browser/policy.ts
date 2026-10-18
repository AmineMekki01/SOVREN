/** Browser traffic is scoped to explicit loopback origins, including redirects. */
import http from 'node:http';
import net from 'node:net';
import type { Socket } from 'node:net';

export function localURL(value: string): URL {
 if (typeof value !== 'string' || value.length > 2000 || /[\x00-\x20\x7f]/.test(value)) throw new Error('Use a local app URL.');
 const url = new URL(value);
 if (!['http:', 'https:'].includes(url.protocol) || !['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
   || url.username || url.password) throw new Error('Browser testing accepts explicit localhost, 127.0.0.1 or ::1 HTTP(S) origins only.');
 if (!url.port) throw new Error('An explicit local development port is required.');
 return url;
}
export function origins(values: string[]) {
 if (!Array.isArray(values) || !values.length || values.length > 6) throw new Error('Choose 1–6 local app origins.');
 return [...new Set(values.map(value => localURL(value).origin))];
}
export function allowedURL(value: string, allowed: string[]) {
 const url = localURL(value);
 if (!allowed.includes(url.origin)) throw new Error('This origin is not enabled for the current browser session.');
 return url;
}
export async function startProxy(allowed: string[]) {
 const sockets = new Set<Socket>();
 const host = (url: URL) => url.hostname === '[::1]' ? '::1' : '127.0.0.1';
 const track = (socket: Socket) => {sockets.add(socket);socket.on('error', () => {});socket.on('close', () => sockets.delete(socket));return socket;};
 const server = http.createServer((request, response) => {
  try {
   const url = allowedURL(request.url || '', allowed);
   if (url.protocol !== 'http:') throw new Error('HTTPS requires a scoped CONNECT tunnel.');
   const upstream = http.request({hostname: host(url), port: Number(url.port), path: url.pathname + url.search,
    method: request.method, headers: {...request.headers, host: url.host}, timeout: 15000}, incoming => {
     response.writeHead(incoming.statusCode || 502, incoming.headers);incoming.pipe(response);
    });
   upstream.on('error', () => {if (!response.headersSent) response.writeHead(502);response.end();});
   upstream.on('socket', track);
   upstream.on('timeout', () => upstream.destroy());request.on('aborted', () => upstream.destroy());
   request.pipe(upstream);
  } catch {response.writeHead(403);response.end('Origin not permitted.');}
 });
 server.on('connection', track);
 server.on('connect', (request, socket, head) => {
  try {
   if (!request.url || !/^(localhost|127\.0\.0\.1|\[::1\]):\d+$/.test(request.url)) throw new Error('Invalid tunnel.');
   const url = allowedURL('https://' + request.url, allowed);
   const upstream = track(net.connect(Number(url.port), host(url), () => {
    socket.write('HTTP/1.1 200 Connection Established\r\n\r\n');if (head.length) upstream.write(head);
    socket.pipe(upstream);upstream.pipe(socket);
   }));
   upstream.on('error', () => socket.destroy());socket.on('close', () => upstream.destroy());
  } catch {socket.end('HTTP/1.1 403 Forbidden\r\n\r\n');}
 });
 server.on('upgrade', (request, socket, head) => {
  try {
   const raw = (request.url || '').replace(/^ws:/, 'http:').replace(/^wss:/, 'https:');
   const url = allowedURL(raw, allowed);
   if (url.protocol !== 'http:') throw new Error('Use CONNECT for TLS.');
   const upstream = track(net.connect(Number(url.port), host(url), () => {
    const headers: Record<string, string | string[] | undefined> = {...request.headers, host: url.host};delete headers['proxy-connection'];
    upstream.write(`${request.method} ${url.pathname + url.search} HTTP/1.1\r\n` + Object.entries(headers).map(([key,value]) => `${key}: ${value}`).join('\r\n') + '\r\n\r\n');
    if (head.length) upstream.write(head);socket.pipe(upstream);upstream.pipe(socket);
   }));
   upstream.on('error', () => socket.destroy());socket.on('close', () => upstream.destroy());
  } catch {socket.end('HTTP/1.1 403 Forbidden\r\n\r\n');}
 });
 await new Promise<void>((resolve,reject) => {server.once('error', reject);server.listen(0, '127.0.0.1', resolve);});
 const address = server.address() as net.AddressInfo;
 return {server: `http://127.0.0.1:${address.port}`, close: async () => {for (const socket of sockets) socket.destroy();await new Promise<void>(resolve => server.close(() => resolve()));}};
}
