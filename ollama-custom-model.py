import argparse

SYSTEM_PROMPT = (
    'Sei uno strumento che analizza il testo. Non commentare e non fare domande. '
    'Estrai solo università, corso di laurea e voto di laurea. Rispondi su tre righe: '
    'Università: ...\nCorso di Laurea: ...\nVoto di Laurea: ...\n'
    'Università e corso devono essere presenti nel testo; lascia vuoti i campi sconosciuti.'
)


def main():
    import ollama

    parser = argparse.ArgumentParser(description='Create or update the Ollama extraction model.')
    parser.add_argument('--name', default='universities-finder')
    parser.add_argument('--base-model', default='qwen3:8b')
    args = parser.parse_args()
    ollama.create(model=args.name, from_=args.base_model, system=SYSTEM_PROMPT)
    print(f'Model ready: {args.name}')


if __name__ == '__main__':
    main()
