class GameError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(condition, message, status=400):
    if not condition:
        raise GameError(message, status)


def integer(value, low, high, label="数值"):
    require(type(value) is int and low <= value <= high,
            f"{label}必须是 {low} 至 {high} 的整数")
    return value


def text(value, limit=200, label="文字"):
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit,
            f"{label}不能为空且最多 {limit} 字")
    return value.strip()
