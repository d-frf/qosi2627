from utils import log_on

CLASSIFIER_LOG_FILE = "classifier.txt"

def log(text):
    log_on(text,CLASSIFIER_LOG_FILE)





if __name__ == '__main__':
    log("Starting classifier")