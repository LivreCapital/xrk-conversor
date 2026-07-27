from setuptools import setup, find_packages

setup(
    name="xrk-toolkit",
    version="0.1.0",
    description="Ferramenta de análise de telemetria de kart a partir de arquivos .xrk (AiM)",
    packages=find_packages(),
    install_requires=[
        "pyxrk",
        "pyarrow",
        "pandas",
        "matplotlib",
        "numpy",
        "flask",
        "gunicorn",
    ],
    entry_points={
        "console_scripts": [
            "xrk-toolkit=xrk_toolkit.cli:main",
        ],
    },
    python_requires=">=3.9",
)
