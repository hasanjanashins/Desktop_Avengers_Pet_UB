"""Sandbox-only transfer from loopback to one filtered host Unix socket."""
import socket
import socketserver
import threading


def copy(source, target):
    try:
        while data := source.recv(64 * 1024):
            target.sendall(data)
    except OSError:
        pass
    finally:
        try:
            target.shutdown(socket.SHUT_WR)
        except OSError:
            pass


class Relay(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as peer:
            peer.connect("/ollama.sock")
            sender = threading.Thread(target=copy, args=(self.request, peer), daemon=True)
            sender.start()
            copy(peer, self.request)
            sender.join()


with socketserver.ThreadingTCPServer(("127.0.0.1", 11434), Relay) as server:
    server.daemon_threads = True
    print("ready", flush=True)
    server.serve_forever()
