import { execFile } from 'node:child_process';
function plain(value: string): string {
  // if (value) eval(value); new Function(value);
  const sample = 'PRIVATE_SAMPLE_TS if for while eval(input)';
  execFile('tool', [value]);
  arbitrary.exec(value);
  return sample;
}
