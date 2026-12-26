"""Install the bundled Windows plotting stack without touching site-packages."""
from pathlib import Path
import subprocess
import sys
import sysconfig


def main():
    vendor = Path(__file__).resolve().parents[1] / 'vendor'
    target = vendor / 'plot312'
    if sys.implementation.cache_tag != 'cpython-312' or sysconfig.get_platform() != 'win-amd64':
        try:
            import matplotlib
        except ImportError:
            sys.exit('Offline wheels require Windows x64 CPython 3.12. Install matplotlib for this interpreter.')
        print('System Matplotlib', matplotlib.__version__)
        return
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check',
                    '--quiet', '--no-index', '--only-binary=:all:', '--find-links', str(vendor / 'plot-wheels'),
                    '--target', str(target), '--upgrade', '--no-compile', 'matplotlib==3.11.2'], check=True)
    subprocess.run([sys.executable, '-I', '-S', '-c', '''
import sys
sys.path.insert(0, sys.argv[1])
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt
plt.plot([0, 1])
plt.gcf().canvas.draw()
print('Offline Matplotlib', mpl.__version__, 'OK')
''', str(target)], check=True)


if __name__ == '__main__':
    main()
