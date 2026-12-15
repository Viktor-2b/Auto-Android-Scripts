from core import connect_device


if __name__ == "__main__":
    d = connect_device()
    print(d.app_current())
