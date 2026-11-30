"""Import tre (lazy) cho thu vien nang chi can khi xu ly, khong can luc mo app.

PERF (v1.6.7): numpy+cv2 (~0,3 s) va PyMuPDF (~0,4 s) truoc day nap ngay luc
``import app.gui`` -> cua so mo cham hon. ``LazyModule`` chi import that o lan
truy cap thuoc tinh dau tien (vd ``np.array``), con ``mod is None`` van dung
nghia cu (None = goi KHONG co tren may, kiem bang find_spec - khong import).

Ham nap truyen vao PHAI chua cau lenh ``import x`` tinh (PyInstaller nhin thay
va dong goi), vd::

    def _load_np():
        import numpy
        return numpy

    np = lazy_module("numpy", _load_np)
"""

import importlib.util
import threading


class LazyModule:
    __slots__ = ("_name", "_loader", "_mod", "_lock", "_err")

    def __init__(self, name, loader):
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_loader", loader)
        object.__setattr__(self, "_mod", None)
        object.__setattr__(self, "_lock", threading.Lock())
        object.__setattr__(self, "_err", None)

    def _load(self):
        mod = object.__getattribute__(self, "_mod")
        if mod is None:
            with object.__getattribute__(self, "_lock"):
                mod = object.__getattribute__(self, "_mod")
                if mod is None:
                    err = object.__getattribute__(self, "_err")
                    if err is not None:  # da hong 1 lan: khong thu lai moi lan goi
                        raise ImportError(f"{object.__getattribute__(self, '_name')}: {err}")
                    try:
                        mod = object.__getattribute__(self, "_loader")()
                    except Exception as e:  # noqa: BLE001 - DLL hong / thieu VC++ ...
                        object.__setattr__(self, "_err", f"{type(e).__name__}: {e}")
                        raise ImportError(f"{object.__getattribute__(self, '_name')}: {e}") from e
                    object.__setattr__(self, "_mod", mod)
        return mod

    def __getattr__(self, attr):
        return getattr(self._load(), attr)

    def __setattr__(self, attr, value):  # vd test gan thuoc tinh len module that
        setattr(self._load(), attr, value)

    def __repr__(self):
        mod = object.__getattribute__(self, "_mod")
        name = object.__getattribute__(self, "_name")
        return f"<LazyModule {name} {'loaded' if mod is not None else 'pending'}>"

    def __bool__(self):
        return True


def available(name):
    """Goi ``name`` co tren may khong (find_spec, KHONG import)."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def lazy_module(name, loader):
    """LazyModule neu goi co tren may, nguoc lai None (giong ``except ImportError``)."""
    return LazyModule(name, loader) if available(name) else None


def loaded(mod):
    """Da import that chua (cho test / do dac)."""
    if isinstance(mod, LazyModule):
        return object.__getattribute__(mod, "_mod") is not None
    return mod is not None


def missing(mod):
    """True neu thu vien KHONG dung duoc: None (khong co tren may) hoac import
    that bai (DLL hong...). Thay cho ``mod is None`` cu - cung nghia, nhung voi
    LazyModule thi import that o day (lan dau) va nho ket qua."""
    if mod is None:
        return True
    if isinstance(mod, LazyModule):
        try:
            mod._load()
        except ImportError:
            return True
    return False
