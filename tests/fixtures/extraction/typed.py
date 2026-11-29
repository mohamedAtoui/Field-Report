from sample_sdk import Client


def show(client: Client):
    return client.users.get(id='demo')
