import datetime

def log_on(text : str,filepath : str):

    if not filepath or filepath == '':
        print(f'[{datetime.datetime.now()}] {text}\n')
        return

    with open(filepath,"a") as file:
        file.write(f'[{datetime.datetime.now()}] {text}\n')


def step_ok(text,filepath: str = None):
    print(f'[OK] - {text}')
    if filepath != None:
        log_on(text,filepath)

def step_fail(text,filepath: str = None):
    print(f'[FAILED] - {text}')
    if filepath != None:
        log_on(text,filepath)

def step_error(text,filepath: str = None):
    print(f'[ERROR] - {text}')
    if filepath != None:
        log_on(text,filepath)

def step_debug(text,filepath: str = None):
    print(f'[DEBUG] - {text}')
    if filepath != None:
        log_on(text,filepath)

def step_info(text,filepath : str = None):
    print(f'[INFO] - {text}')
    if filepath != None:
        log_on(text,filepath)

def byte_and(t):
    return t & 0b11111111