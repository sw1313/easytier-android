package com.hfzy.easytier;

import java.io.BufferedReader;
import java.io.EOFException;
import java.io.InputStreamReader;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/** Standalone emulator shell client for the loopback exit peer's HTTP fixture. */
public final class ExitHttpProbe {
    public static void main(String[] args) {
        try (Socket socket = new Socket()) {
            socket.connect(new InetSocketAddress("198.18.0.1", 21130), 5000);
            socket.setSoTimeout(15000);
            socket.getOutputStream().write("GET /exit-probe.txt HTTP/1.0\r\n\r\n".getBytes(StandardCharsets.US_ASCII));
            BufferedReader reader = new BufferedReader(new InputStreamReader(socket.getInputStream(), StandardCharsets.US_ASCII));
            String status = reader.readLine();
            if (status == null || !status.matches("HTTP/1\\.[01] 200 .*")) {
                throw new IllegalStateException("HTTP status " + status);
            }
            int length = -1;
            for (String header; ; ) {
                header = reader.readLine();
                if (header == null) throw new EOFException("Incomplete HTTP headers");
                if (header.isEmpty()) break;
                if (header.regionMatches(true, 0, "Content-Length:", 0, 15)) {
                    length = Integer.parseInt(header.substring(15).trim());
                }
            }
            if (length != "exit-proxy-ok\n".length()) throw new IllegalStateException("Unexpected body length " + length);
            char[] body = new char[length];
            for (int offset = 0; offset < length; ) {
                int count = reader.read(body, offset, length - offset);
                if (count < 0) throw new EOFException("Incomplete HTTP body");
                offset += count;
            }
            System.out.print(body);
        } catch (Exception error) {
            System.out.println(error.toString());
            System.exit(1);
        }
    }
}
