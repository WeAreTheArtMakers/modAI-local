FROM modai-replay:pandas
# Older pandas JSON extensions expect NumPy's former Py3 pointer return macro.
ENV CFLAGS="-O0 -g0 -Wno-error=attributes -DNUMPY_IMPORT_ARRAY_RETVAL=NULL"
RUN pip install --no-cache-dir openpyxl==3.0.5 xlrd==1.2.0 xlwt==1.3.0 XlsxWriter==1.3.7
