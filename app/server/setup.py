from setuptools import setup, find_packages

def read_requirements():
    with open("requirements.txt", "r") as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]

setup(
    name="fireshare",
    version="1.0",
    packages=find_packages(),
    # The font the video editor's text is drawn with (edit_text.py).
    package_data={"fireshare": ["fonts/*"]},
    entry_points={
        "console_scripts": [
            "fireshare=fireshare.cli:cli"
        ]
    },
    install_requires=read_requirements(),
)
