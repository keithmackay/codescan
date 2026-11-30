import pickle, subprocess, os, tempfile, requests, urllib3, hashlib, yaml
def inspect(value):
    eval(value)
    pickle.loads(value)
    subprocess.run(value, shell=True)
    os.system(value)
    tempfile.mktemp()
    requests.get(value, verify=False)
    hashlib.md5(value)
    yaml.load(value)
