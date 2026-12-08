class FileReader:
    def readLines(self):
        with open(self.file) as f:
            lines = f.readlines()
            return lines

    def __init__(self, file):
        self.file = file
