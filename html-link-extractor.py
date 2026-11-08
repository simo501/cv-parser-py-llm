import argparse
from pathlib import Path
from bs4 import BeautifulSoup


def extract_links(input_path, output_path):
    soup = BeautifulSoup(Path(input_path).read_text(encoding='utf-8'), 'html.parser')
    links = [a['href'] for a in soup.find_all('a', title='Curriculum vitae', href=True)]
    Path(output_path).write_text('\n'.join(links) + ('\n' if links else ''), encoding='utf-8')
    print(f'Estratti {len(links)} link.')


def main():
    parser = argparse.ArgumentParser(description='Extract CV links from an HTML file.')
    parser.add_argument('-i', '--input-html', required=True)
    parser.add_argument('-o', '--output-links', required=True)
    args = parser.parse_args()
    extract_links(args.input_html, args.output_links)


if __name__ == '__main__':
    main()
