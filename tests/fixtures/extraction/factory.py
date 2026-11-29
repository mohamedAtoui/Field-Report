from sample_sdk import Client


def make():
    return Client()

client = make()
client.users.list()
