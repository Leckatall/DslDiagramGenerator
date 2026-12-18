from dsl_diagram.providers import MessageProvider, ProviderDescriptor


def register() -> ProviderDescriptor:
    return ProviderDescriptor(1, {"signal": MessageProvider((2, 6))})
