FROM python:3.12-slim

RUN pip install --no-cache-dir pandas==2.2.3 numpy==2.1.3 plotly==5.24.1 scipy==1.14.1 openpyxl==3.1.5 pyarrow==18.1.0 statsmodels==0.14.4

RUN useradd -m -u 1000 sandbox
USER sandbox

COPY --chown=sandbox:sandbox run.py /harness/run.py

ENTRYPOINT ["python", "/harness/run.py"]
