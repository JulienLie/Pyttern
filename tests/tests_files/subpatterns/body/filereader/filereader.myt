$|FileReaderClass(?clazz, ?file): ?body

$# Class_init_first
class ?clazz:
    def __init__(self, ?fileIn):
        self.?file = ?fileIn

    ?body

$# Class_init_after
class ?clazz:
    ?body

    def __init__(self, ?fileIn):
        self.?file = ?fileIn



$|ReadMethod(?method, ?file): ?body

$# with_open
def ?method(self):
    with open(self.?file) as ?reader:
        ?body


$# open_method
def ?method(self):
    ?reader = open(self.?file)
    ?body
    ?reader.close()
