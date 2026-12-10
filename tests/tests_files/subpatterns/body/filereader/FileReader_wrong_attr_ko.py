class FileReader:
    def __init__(self, file):
        self.filepath = file

    def readLines(self):
        with open(self.file) as f:
            lines = f.readlines()
            return lines

    def readFromStart(self, size):
        with open(self.filepath) as f:
            val = f.read(size)
            return val

    def readFromByte(self, size, offset):
        with open(self.filepath) as f:
            f.read(offset)
            v = f.read(size)
            return v
