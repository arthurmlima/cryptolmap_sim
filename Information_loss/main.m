clear all
clc
close all

% Information loss: remove a block of the cipher image and decrypt it.
% Run from this folder (Linux): matlab -batch main  (or open it in MATLAB)

% Model: "reference" = gcc/double implementation of the manuscript (common/main.cpp)
%        "board"     = bit-exact model of the HW/SW board (board_exact/)
MODEL = "reference";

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
aux_c = enc.cipher;

loss_image = aux_c;

% Information loss - 256 x 256
for i = 128:383
    for j = 128:383
        loss_image(i,j) = 0;
    end
end

% loss_image = aux_c;
% % Information loss - 512 x 256
% for i = 1:512
%     for j = 1:256
%         loss_image(i,j) = 0;
%     end
% end

figure(4)
imshow(loss_image)

% Decryption: bit-XOR with the keystream, then inverse permutation
decrypted_image = cryptolmap_decrypt(loss_image, enc.keystream, enc.position);

figure(5)
imshow(decrypted_image)
fprintf('PSNR of the decrypted image: %.2f dB\n', psnr(decrypted_image, Image));
