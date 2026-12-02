"""Run the single-process table: python run.py --host 0.0.0.0 --port 5000."""
import argparse
import importlib.util
import socket
import sys


def main():
    parser = argparse.ArgumentParser(description="山屋惊魂基础版联机桌面")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8721)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口必须为 1–65535")
    packages = {"flask": "Flask", "waitress": "waitress", "pypdf": "pypdf"}
    missing = [package for module, package in packages.items() if importlib.util.find_spec(module) is None]
    if missing:
        print("缺少 Python 包：" + ", ".join(missing))
        print("请统一安装：python -m pip install -r requirements.txt")
        return 1
    from main.app import create_app
    from main.catalog import ROOT
    from main.lease import RuntimeLease
    from waitress import serve
    lease = RuntimeLease(ROOT / "data" / "runtime")
    try:
        lease.__enter__()
        app = create_app()
    except Exception as error:
        lease.__exit__()
        print(f"启动失败：{error}", file=sys.stderr)
        return 1
    store = app.extensions["game_store"]
    print("组件摘要校验通过：12 人物 / 47 房间 / 45 板块 / 80 卡牌 / 50 作祟", flush=True)
    print(store.recovery_notice, flush=True)
    print(f"本机访问：http://127.0.0.1:{args.port}", flush=True)
    if args.host == "0.0.0.0":
        try:
            addresses = sorted({entry[4][0] for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)})
            for address in addresses:
                if not address.startswith("127."):
                    print(f"局域网候选：http://{address}:{args.port}", flush=True)
        except OSError:
            print("请用 ipconfig 查看本机实际 IPv4 地址。", flush=True)
    else:
        print(f"监听：http://{args.host}:{args.port}", flush=True)
    print("单进程 / 32 线程 / 最多 16 条 SSE 连接；Ctrl+C 停止。", flush=True)
    try:
        serve(app, host=args.host, port=args.port, threads=32, channel_timeout=60)
    except KeyboardInterrupt:
        pass
    finally:
        lease.__exit__()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
