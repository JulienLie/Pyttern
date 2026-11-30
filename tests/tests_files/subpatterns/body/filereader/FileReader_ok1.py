class FileReader:
    def __init__(self, file):
        self.file = file

    def readLines(self):
        with open(self.file) as f:
            lines = f.readlines()
            return lines

    def readFromStart(self, size):
        with open(self.file) as f:
            val = f.read(size)
            return val

    def readFromByte(self, size, offset):
        with open(self.file) as f:
            f.read(offset)
            v = f.read(size)
            return v