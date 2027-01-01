"""The one failure of the SPL emulation: the emulator answers it with the API's 400."""


class SplError(Exception):
    pass
