import sys
import os
import subprocess

# Cari python di dalam venv
current_dir = os.path.dirname(os.path.abspath(__file__))
venv_python = os.path.join(current_dir, "venv", "Scripts", "python.exe")
auto_hunter_script = os.path.join(current_dir, "auto_hunter.py")

# Jika dijalankan pakai python biasa (bukan venv), otomatis alihkan ke venv
if os.path.exists(venv_python) and sys.executable.lower() != venv_python.lower():
    try:
        subprocess.run([venv_python, auto_hunter_script] + sys.argv[1:])
    except KeyboardInterrupt:
        pass
else:
    # Sudah di dalam venv, langsung import dan jalankan
    import asyncio
    import auto_hunter
    asyncio.run(auto_hunter.run_autonomous_hunter())
