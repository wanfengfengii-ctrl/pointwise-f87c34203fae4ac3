import argparse
from http.server import ThreadingHTTPServer
from threading import Thread

from bench.web import make_station_handler
from handoff.desk_web import make_desk_handler


def main():
    parser = argparse.ArgumentParser(description="启动套印带班台和工位")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--station-port", type=int, default=8766)
    parser.add_argument("--desk-db", default="desk.sqlite3")
    parser.add_argument("--station-db", default="station.sqlite3")
    args = parser.parse_args()
    if args.host != "127.0.0.1":
        parser.error("带班台和工位只监听 127.0.0.1")

    with ThreadingHTTPServer((args.host, args.port), make_desk_handler(args.desk_db)) as desk:
        desk_url = f"http://127.0.0.1:{desk.server_port}"
        handler = make_station_handler(args.station_db, desk_url)
        with ThreadingHTTPServer((args.host, args.station_port), handler) as station:
            worker = Thread(target=station.serve_forever)
            worker.start()
            try:
                print(f"带班台 {desk_url}/", flush=True)
                print(f"工位 http://127.0.0.1:{station.server_port}/", flush=True)
                desk.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                station.shutdown()
                worker.join()


if __name__ == "__main__":
    main()
