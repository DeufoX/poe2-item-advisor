"""Usa o próprio Lua do Path of Building (lua51.dll da instalação dele) via ctypes.

O PoB precisa da versão modificada do LuaJIT que vem com ele (tem `+=` e `?.`), então o motor dele é
carregado direto da pasta de instalação.
"""
import ctypes
import os
from pathlib import Path

LUA_GLOBALSINDEX = -10002


class LuaError(Exception):
    pass


class Lua:
    def __init__(self, pob_dir: Path):
        pob_dir = Path(pob_dir)
        os.add_dll_directory(str(pob_dir))
        self.dll = d = ctypes.CDLL(str(pob_dir / "lua51.dll"))
        d.luaL_newstate.restype = ctypes.c_void_p
        d.luaL_openlibs.argtypes = [ctypes.c_void_p]
        d.luaL_loadbuffer.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
        d.lua_pcall.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        d.lua_tolstring.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(ctypes.c_size_t)]
        d.lua_tolstring.restype = ctypes.c_void_p
        d.lua_settop.argtypes = [ctypes.c_void_p, ctypes.c_int]
        d.lua_gettop.argtypes = [ctypes.c_void_p]
        d.lua_pushlstring.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
        d.lua_setfield.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]
        self.L = d.luaL_newstate()
        d.luaL_openlibs(self.L)

    def _tostr(self, idx):
        n = ctypes.c_size_t()
        p = self.dll.lua_tolstring(self.L, idx, ctypes.byref(n))
        return ctypes.string_at(p, n.value).decode("utf-8", "replace") if p else None

    def run(self, code: str, name="chunk"):
        """Roda o código. Se ele retornar um valor, devolve como texto (use dkjson para estruturas)."""
        b = code.encode("utf-8")
        top = self.dll.lua_gettop(self.L)
        if self.dll.luaL_loadbuffer(self.L, b, len(b), ("=" + name).encode()) != 0 or \
                self.dll.lua_pcall(self.L, 0, 1, 0) != 0:
            msg = self._tostr(-1)
            self.dll.lua_settop(self.L, top)
            raise LuaError(msg)
        out = self._tostr(-1)
        self.dll.lua_settop(self.L, top)
        return out

    def set_string(self, name: str, value: str):
        b = value.encode("utf-8")
        self.dll.lua_pushlstring(self.L, b, len(b))
        self.dll.lua_setfield(self.L, LUA_GLOBALSINDEX, name.encode())
