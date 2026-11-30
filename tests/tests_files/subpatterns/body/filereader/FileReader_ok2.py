class FileReader:
    def __init__(self, file):
        self.file = file

    def readLines(self):
        f = open(self.file)
        lines = f.readlines()
        f.close()
        return lines

    def readFromStart(self, size):
        f = open(self.line)
        val = f.read(size)
        f.close()
        return val

    def readFromByte(self, size, offset):
        f = open(self.file)
        f.read(offset)
        v = f.read(size)
        f.close()
        return v