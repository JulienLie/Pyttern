class FileReader:
    def __init__(self, file):
        self.file = file

    def readLines(self):
        lines = self.file.readlines()
        return lines

    def readFromStart(self, size):
        val = self.file.read(size)
        return val

    def readFromByte(self, size, offset):
        self.file.read(offset)
        v = self.file.read(size)
        return v
