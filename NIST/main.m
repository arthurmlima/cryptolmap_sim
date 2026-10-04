clear all
clc
close all

% Write the keystream as ASCII bits for the NIST SP 800-22 test suite.
% Run from this folder (Linux): matlab -batch main  (or open it in MATLAB)
% Then run the suite, e.g.  python3 ../analysis/run_all.py  (runs sts-2.1.2), or
% sts-2.1.2/assess 2097152  with NIST.txt as input file.

% Model: "reference" = gcc/double implementation of the manuscript (common/main.cpp)
%        "board"     = bit-exact model of the HW/SW board (board_exact/)
MODEL = "reference";

% Bit order of NIST.txt
%   "byte"      MSB-first bits of every keystream byte, bytes in sequence
%   "bitplane"  order produced by the original script (fprintf('%s', dec2bin(key,8))
%               prints the char matrix column by column: the MSB of every
%               byte first, then the next bit plane, ...). The NIST table of the
%               manuscript was computed on this order.
BIT_ORDER = "byte";

% Select image (plane, baboon, couple, gray, lake, tank)
IMAGE = 'plane.tif';

addpath(fullfile('..','common'));
Image = imread(fullfile('..','Images',IMAGE));
[Height,Width] = size(Image);

enc = cryptolmap_encrypt(Image, MODEL);
figure(1)
imshow(enc.plain);
figure(2)
imshow(enc.permuted);
figure(3)
imshow(enc.cipher);

key = reshape(enc.keystream', [], 1);          % keystream in generation order
key_bin = dec2bin(key,8);                      % one row per byte, MSB first
if BIT_ORDER == "byte"
    key_bin = key_bin';                        % column-major output = byte order
end
fid = fopen('NIST.txt','w','native');
fprintf(fid,'%s',key_bin);
fclose(fid);
fprintf('NIST.txt: %d bits, %s order, %s model\n', numel(key_bin), BIT_ORDER, MODEL);
