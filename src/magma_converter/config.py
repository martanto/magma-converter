import os
from dotenv import dotenv_values

_magma_user_dir: str = os.path.join(os.path.expanduser('~'), '.magma')
os.makedirs(_magma_user_dir, exist_ok=True)

_default_config = {
    'TYPE': 'production',
    'DEBUG': False,
    'DATABASE_DRIVER': 'sqlite',
    'DATABASE_LOCATION': _magma_user_dir
}

config = {
    **_default_config,
    **dotenv_values(".env.local"),
    **dotenv_values(".env")
}
