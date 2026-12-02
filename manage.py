"""Local host seat recovery. Stop run.py before using this command."""
import argparse
import hashlib
import secrets
from main.catalog import Catalog, ROOT
from main.game_store import GameStore
from main.lease import RuntimeLease


def main():
    parser = argparse.ArgumentParser(description="主机本地座位管理；先停止游戏服务")
    parser.add_argument("command", choices=("list", "reset-seat"))
    parser.add_argument("nickname", nargs="?")
    args = parser.parse_args()
    runtime = ROOT / "data" / "runtime"
    if not (runtime / "game_state.json").exists() and not (runtime / "game_state.bak").exists():
        parser.error("还没有对局存档")
    try:
        with RuntimeLease(runtime):
            store = GameStore(Catalog(), runtime)
            if args.command == "list":
                for pid, player in store.state["players"].items():
                    print(f"{player['nickname']}  座次={player['seat_no'] or '未分配'}  {pid}")
                return
            matches = [p for p in store.state["players"].values() if p["nickname"] == args.nickname or p["id"] == args.nickname]
            if len(matches) != 1:
                parser.error("昵称不存在或不唯一；运行 python manage.py list 查看后使用精确玩家 ID")
            player = matches[0]
            code = secrets.token_hex(16)
            player["recovery_hash"] = hashlib.sha256(code.encode()).hexdigest()
            store.state["undo_state"] = None
            store.state["version"] += 1
            store._save(store.state)
            print(f"座位 {player['nickname']} 的新恢复码：{code}")
            print("请把恢复码交给该玩家，再启动服务；原恢复码不再可用。")
    except RuntimeError as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
