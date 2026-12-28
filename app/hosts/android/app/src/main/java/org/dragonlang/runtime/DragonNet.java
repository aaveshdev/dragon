package org.dragonlang.runtime;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicLong;
import javax.net.ssl.SSLParameters;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;

/**
 * net.request and net.ws_* for Android apps. The native library calls {@link #call}; the work
 * runs on a background thread because Android forbids network access on the main thread.
 *
 * Fields in a request are a 4-byte big-endian length followed by that many bytes. A reply starts
 * with a status byte: 0 for success (1 and 2 also carry data for a received message), and 255 for
 * an error whose text follows.
 */
public final class DragonNet {
    private static final int HTTP = 1, WS_OPEN = 2, WS_SEND = 3, WS_RECEIVE = 4, WS_CLOSE = 5;
    private static final int MESSAGE_LIMIT = 64 * 1024 * 1024;
    private static final ExecutorService POOL = Executors.newCachedThreadPool(task -> {
        Thread thread = new Thread(task, "dragon-net");
        thread.setDaemon(true);
        return thread;
    });
    private static final Map<Long, WebSocket> SOCKETS = new ConcurrentHashMap<>();
    private static final AtomicLong NEXT = new AtomicLong(1);

    private DragonNet() {}

    public static byte[] call(int op, long handle, byte[] input) {
        try {
            return POOL.submit(() -> run(op, handle, input)).get();
        } catch (ExecutionException e) {
            return error(e.getCause());
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return error(e);
        }
    }

    private static byte[] run(int op, long handle, byte[] input) throws Exception {
        if (op == HTTP) return http(fields(input));
        if (op == WS_OPEN) {
            List<byte[]> in = fields(input);
            WebSocket socket = new WebSocket(text(in.get(0)), text(in.get(1)), Integer.parseInt(text(in.get(2))));
            long id = NEXT.getAndIncrement();
            SOCKETS.put(id, socket);
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            out.write(0);
            for (int shift = 56; shift >= 0; shift -= 8) out.write((int) (id >>> shift) & 255);
            return out.toByteArray();
        }
        WebSocket socket = SOCKETS.get(handle);
        if (socket == null) throw new IOException("not connected");
        if (op == WS_SEND) {
            byte[] payload = new byte[input.length - 1];
            System.arraycopy(input, 1, payload, 0, payload.length);
            socket.send(input[0], payload);
            return new byte[] {0};
        }
        if (op == WS_RECEIVE) return socket.receive(Integer.parseInt(text(input)));
        if (op == WS_CLOSE) {
            SOCKETS.remove(handle);
            socket.close();
            return new byte[] {0};
        }
        throw new IOException("unknown network operation");
    }

    private static byte[] error(Throwable e) {
        String message = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
        byte[] body = message.replace('\0', ' ').getBytes(StandardCharsets.UTF_8);
        byte[] out = new byte[body.length + 1];
        out[0] = (byte) 255;
        System.arraycopy(body, 0, out, 1, body.length);
        return out;
    }

    private static List<byte[]> fields(byte[] input) {
        List<byte[]> out = new ArrayList<>();
        int at = 0;
        while (at + 4 <= input.length) {
            int size = ((input[at] & 255) << 24) | ((input[at + 1] & 255) << 16)
                    | ((input[at + 2] & 255) << 8) | (input[at + 3] & 255);
            at += 4;
            byte[] field = new byte[size];
            System.arraycopy(input, at, field, 0, size);
            out.add(field);
            at += size;
        }
        return out;
    }

    private static String text(byte[] bytes) {
        return new String(bytes, StandardCharsets.UTF_8);
    }

    private static List<String[]> headers(String lines) {
        List<String[]> out = new ArrayList<>();
        for (String line : lines.split("\n")) {
            int colon = line.indexOf(':');
            if (colon > 0) out.add(new String[] {line.substring(0, colon), line.substring(colon + 1).trim()});
        }
        return out;
    }

    private static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] chunk = new byte[16384];
        int n;
        while ((n = in.read(chunk)) >= 0) {
            out.write(chunk, 0, n);
            if (out.size() > 4 * MESSAGE_LIMIT) throw new IOException("response too large");
        }
        return out.toByteArray();
    }

    // Fields: method, url, header lines, timeout in ms, "1" when there is a body, body.
    private static byte[] http(List<byte[]> in) throws IOException {
        String method = text(in.get(0));
        String url = text(in.get(1));
        if (!url.contains("://")) url = "http://" + url;
        String lower = url.toLowerCase(Locale.ROOT);
        if (!lower.startsWith("http://") && !lower.startsWith("https://")) throw new IOException("unsupported protocol");
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        try {
            int timeout = Integer.parseInt(text(in.get(3)));
            connection.setConnectTimeout(timeout);
            connection.setReadTimeout(timeout);
            connection.setRequestMethod(method);
            for (String[] header : headers(text(in.get(2)))) connection.setRequestProperty(header[0], header[1]);
            if (text(in.get(4)).equals("1") && !method.equals("GET") && !method.equals("HEAD")) {
                byte[] body = in.get(5);
                connection.setDoOutput(true);
                connection.setFixedLengthStreamingMode(body.length);
                try (OutputStream out = connection.getOutputStream()) {
                    out.write(body);
                }
            }
            int status = connection.getResponseCode();
            byte[] body = new byte[0];
            InputStream stream = status < 400 ? connection.getInputStream() : connection.getErrorStream();
            if (stream != null) {
                try (InputStream open = stream) {
                    body = readAll(open);
                }
            }
            StringBuilder head = new StringBuilder();
            for (Map.Entry<String, List<String>> entry : connection.getHeaderFields().entrySet()) {
                if (entry.getKey() == null || entry.getValue().isEmpty()) continue;
                head.append(entry.getKey().toLowerCase(Locale.ROOT)).append(':')
                        .append(entry.getValue().get(entry.getValue().size() - 1)).append("\r\n");
            }
            byte[] headBytes = head.toString().getBytes(StandardCharsets.UTF_8);
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            out.write(0);
            for (int value : new int[] {status, headBytes.length}) {
                for (int shift = 24; shift >= 0; shift -= 8) out.write((value >>> shift) & 255);
            }
            out.write(headBytes);
            out.write(body);
            return out.toByteArray();
        } finally {
            connection.disconnect();
        }
    }

    /** A small RFC 6455 client; Android has none without an extra library. */
    private static final class WebSocket {
        private final Socket socket;
        private final InputStream in;
        private final OutputStream out;
        private final SecureRandom random = new SecureRandom();
        // A frame may be cut short by a receive timeout, so partial input is kept here.
        private byte[] pending = new byte[0];
        private final ByteArrayOutputStream message = new ByteArrayOutputStream();
        private int messageType;
        private boolean closed;

        WebSocket(String url, String headerLines, int timeout) throws Exception {
            URI uri = new URI(url);
            boolean secure = "wss".equalsIgnoreCase(uri.getScheme());
            String host = uri.getHost();
            if (host == null) throw new IOException("invalid URL");
            int port = uri.getPort() >= 0 ? uri.getPort() : secure ? 443 : 80;
            Socket plain = new Socket();
            plain.connect(new InetSocketAddress(host.replace("[", "").replace("]", ""), port), timeout);
            plain.setSoTimeout(timeout);
            if (secure) {
                SSLSocket tls = (SSLSocket) ((SSLSocketFactory) SSLSocketFactory.getDefault())
                        .createSocket(plain, host, port, true);
                SSLParameters parameters = tls.getSSLParameters();
                parameters.setEndpointIdentificationAlgorithm("HTTPS");
                tls.setSSLParameters(parameters);
                tls.startHandshake();
                socket = tls;
            } else {
                socket = plain;
            }
            in = new BufferedInputStream(socket.getInputStream());
            out = socket.getOutputStream();
            byte[] nonce = new byte[16];
            random.nextBytes(nonce);
            String key = Base64.getEncoder().encodeToString(nonce);
            String path = uri.getRawPath() == null || uri.getRawPath().isEmpty() ? "/" : uri.getRawPath();
            if (uri.getRawQuery() != null) path += "?" + uri.getRawQuery();
            StringBuilder request = new StringBuilder("GET ").append(path).append(" HTTP/1.1\r\nHost: ").append(host);
            if (uri.getPort() >= 0) request.append(':').append(port);
            request.append("\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: ")
                    .append(key).append("\r\n");
            for (String[] header : headers(headerLines)) request.append(header[0]).append(": ").append(header[1]).append("\r\n");
            out.write(request.append("\r\n").toString().getBytes(StandardCharsets.UTF_8));
            out.flush();
            String status = line();
            if (!status.contains(" 101")) throw new IOException("WebSocket upgrade refused: " + status);
            String accept = null;
            for (String header = line(); !header.isEmpty(); header = line()) {
                if (header.toLowerCase(Locale.ROOT).startsWith("sec-websocket-accept:")) accept = header.substring(21).trim();
            }
            MessageDigest sha = MessageDigest.getInstance("SHA-1");
            String expected = Base64.getEncoder().encodeToString(
                    sha.digest((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").getBytes(StandardCharsets.US_ASCII)));
            if (!expected.equals(accept)) throw new IOException("WebSocket handshake did not match");
        }

        private String line() throws IOException {
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            for (int c = in.read(); c != '\n'; c = in.read()) {
                if (c < 0) throw new IOException("connection closed during handshake");
                if (c != '\r') bytes.write(c);
                if (bytes.size() > 16384) throw new IOException("handshake line too long");
            }
            return new String(bytes.toByteArray(), StandardCharsets.UTF_8);
        }

        synchronized void send(int type, byte[] payload) throws IOException {
            if (closed) throw new IOException("closed");
            frame(type, payload);
        }

        // Client frames are always masked.
        private void frame(int opcode, byte[] payload) throws IOException {
            ByteArrayOutputStream bytes = new ByteArrayOutputStream(payload.length + 14);
            bytes.write(0x80 | opcode);
            if (payload.length < 126) {
                bytes.write(0x80 | payload.length);
            } else if (payload.length < 65536) {
                bytes.write(0x80 | 126);
                bytes.write(payload.length >>> 8);
                bytes.write(payload.length & 255);
            } else {
                bytes.write(0x80 | 127);
                for (int shift = 56; shift >= 0; shift -= 8) bytes.write((int) ((long) payload.length >>> shift) & 255);
            }
            byte[] mask = new byte[4];
            random.nextBytes(mask);
            bytes.write(mask);
            for (int i = 0; i < payload.length; i++) bytes.write(payload[i] ^ mask[i & 3]);
            bytes.writeTo(out);
            out.flush();
        }

        // Makes at least `size` bytes available, or throws SocketTimeoutException.
        private void fill(int size) throws IOException {
            while (pending.length < size) {
                byte[] chunk = new byte[Math.max(4096, Math.min(1 << 20, size - pending.length))];
                int n = in.read(chunk);
                if (n < 0) throw new IOException("closed");
                byte[] joined = new byte[pending.length + n];
                System.arraycopy(pending, 0, joined, 0, pending.length);
                System.arraycopy(chunk, 0, joined, pending.length, n);
                pending = joined;
            }
        }

        synchronized byte[] receive(int wait) throws IOException {
            if (closed) return new byte[] {3};
            socket.setSoTimeout(wait < 0 ? 0 : Math.max(1, wait));
            try {
                while (true) {
                    fill(2);
                    boolean last = (pending[0] & 0x80) != 0;
                    int opcode = pending[0] & 15;
                    long size = pending[1] & 127;
                    int at = 2;
                    if (size == 126) {
                        fill(4);
                        size = ((pending[2] & 255) << 8) | (pending[3] & 255);
                        at = 4;
                    } else if (size == 127) {
                        fill(10);
                        size = 0;
                        for (int i = 2; i < 10; i++) size = (size << 8) | (pending[i] & 255);
                        at = 10;
                    }
                    if ((pending[1] & 0x80) != 0 || size < 0 || size + message.size() > MESSAGE_LIMIT) {
                        throw new IOException("bad frame");
                    }
                    fill(at + (int) size);
                    byte[] payload = new byte[(int) size];
                    System.arraycopy(pending, at, payload, 0, payload.length);
                    byte[] rest = new byte[pending.length - at - payload.length];
                    System.arraycopy(pending, at + payload.length, rest, 0, rest.length);
                    pending = rest;
                    if (opcode == 8) {
                        closed = true;
                        frame(8, payload);
                        return new byte[] {3};
                    }
                    if (opcode == 9) {
                        frame(10, payload);
                        continue;
                    }
                    if (opcode == 10) continue;
                    if (opcode != 0) {
                        message.reset();
                        messageType = opcode;
                    }
                    message.write(payload);
                    if (last) {
                        byte[] whole = message.toByteArray();
                        message.reset();
                        byte[] result = new byte[whole.length + 1];
                        result[0] = (byte) (messageType == 2 ? 2 : 1);
                        System.arraycopy(whole, 0, result, 1, whole.length);
                        return result;
                    }
                }
            } catch (SocketTimeoutException e) {
                return new byte[] {0};
            } catch (IOException e) {
                closed = true;
                return new byte[] {3};
            }
        }

        void close() {
            try {
                if (!closed) frame(8, new byte[0]);
            } catch (IOException ignored) {
                // The peer may already have gone.
            }
            closed = true;
            try {
                socket.close();
            } catch (IOException ignored) {
                // Nothing more to release.
            }
        }
    }
}
