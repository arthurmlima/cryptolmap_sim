clear all
clc
close all

% Noise attack: add noise to the cipher image and decrypt it.
% Run from this folder (Linux): matlab -batch main  (or open it in MATLAB)

% Model: "reference" = gcc/double implementation of the manuscript (common/main.cpp)
%        "board"     = bit-exact model of the HW/SW board (board_exact/)
MODEL = "reference";

% Select image (plane, baboon, couple, gray, lake, tank)
IMAGE = 'plane.tif';

rng(2024);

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
aux_c = enc.cipher;

% Add white gaussian noise in the cipher-image
noise_image = imnoise(aux_c,'gaussian',0,0.001);

% Add "salt and pepper" noise in the cipher-image
%noise_image = imnoise(aux_c,'salt & pepper',0.125);

figure(4)
imshow(noise_image)

% Decryption: bit-XOR with the keystream, then inverse permutation
decrypted_image = cryptolmap_decrypt(noise_image, enc.keystream, enc.position);

figure(5)
imshow(decrypted_image)
fprintf('PSNR of the decrypted image: %.2f dB\n', psnr(decrypted_image, Image));
