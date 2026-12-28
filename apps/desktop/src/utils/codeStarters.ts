export const FREE_CODE_STARTERS: Record<string, string> = {
  python: 'print("Hello, world!")\n',
  c: '#include <stdio.h>\n\nint main(void) {\n    printf("Hello, world!\\n");\n    return 0;\n}\n',
  cpp: '#include <iostream>\n\nint main() {\n    std::cout << "Hello, world!\\n";\n    return 0;\n}\n',
};

export function freeCodeStarter(language: string): string {
  return FREE_CODE_STARTERS[language] || FREE_CODE_STARTERS.python;
}
