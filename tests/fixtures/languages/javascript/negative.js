import { execFile } from 'node:child_process';
function plain(value) {
  // if (value) eval(value); new Function(value);
  const sample = 'PRIVATE_SAMPLE_JS if for while eval(input)';
  execFile('tool', [value]);
  arbitrary.exec(value);
  return sample;
}
