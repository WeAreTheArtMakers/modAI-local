FROM python:3.8-slim-bookworm AS base
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir pytest==6.2.5 hypothesis==5.49.0 mock==4.0.3 pytest-mock==3.10.0 \
    click==7.1.2 requests==2.28.2 tornado==6.1 python-daemon==2.3.2 setuptools==65.7.0 \
    numpy==1.19.5 pandas==1.1.1 scipy==1.5.4 matplotlib==3.3.2
RUN pip install --no-cache-dir psutil==5.9.8 six==1.16.0 colorama==0.4.6 decorator==4.4.2 pathlib2 \
    appdirs==1.4.4 toml==0.10.2 typed-ast==1.5.5 regex pathspec==0.8.1 pyyaml==6.0.1 \
    pydantic==1.5.1 starlette==0.13.4 jinja2==2.11.3 markupsafe==2.0.1 binaryornot \
    jinja2-time whichcraft future pexpect pyquery pyopenssl==23.3.0 botocore boto3 \
    scrapy==2.5.1 twisted==21.7.0 lxml==4.9.3 parsel==1.6.0 w3lib==1.22.0 \
    responses==0.23.3 pygments requests-toolbelt nose==1.3.7 more-itertools \
    aiofiles aiohttp==3.8.6 httptools==0.5.0 websockets==8.1 multidict==5.2.0 ujson==5.8.0

FROM base AS extended
RUN pip install --no-cache-dir --no-deps pandas==1.0.5 && pip install --prefer-binary --no-cache-dir \
    "numpy==1.19.5" python-dateutil==2.8.2 pytz==2020.1 pyte==0.8.1 mypy-extensions==0.4.3 \
    testfixtures==6.18.5 python-toolbox==1.0.9 pytest-asyncio==0.16.0 \
    theano==1.0.5 h5py==2.10.0 keras-applications==1.0.8 keras-preprocessing==1.1.2 \
    spacy==2.3.9 pytest-cov==2.12.1 "jinja2==2.11.3" "markupsafe==2.0.1" "click==7.1.2"
ENV KERAS_BACKEND=theano THEANO_FLAGS=blas.ldflags=,cxx=,device=cpu,floatX=float32
