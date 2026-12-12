FROM python:3.11-slim

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip "setuptools>=84.2.1" "wheel>=0.46.2" \
    && pip install --no-cache-dir -r requirements.txt \
    && python -c "import ensurepip; from pathlib import Path; bundled = Path(ensurepip.__file__).parent / '_bundled'; [archive.unlink() for archive in bundled.glob('setuptools-*.whl')]"

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
