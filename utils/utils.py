import datetime

def log_on(text : str,filepath : str):

    if not filepath or filepath == '':
        print(f'[{datetime.datetime.now()}] {text}\n')
        return

    with open(filepath,"a") as file:
        file.write(f'[{datetime.datetime.now()}] {text}\n')