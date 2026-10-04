clear all
clc
close all

% Entropy, histogram and adjacent-pixel correlation of plain and cipher images.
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
aux_a = enc.plain;
figure(2)
imshow(enc.permuted);
figure(3)
imshow(enc.cipher);
aux_b = enc.cipher;

% Entropy
disp('-----------------Entropy - Plain Image----------------');
entropia = myentropy(aux_a(:))

% Entropy
disp('----------------Entropy - Cipher Image----------------');
entropia = myentropy(aux_b(:))

% Histogram
figure(4)
myimhist(aux_a)

% Histogram
figure(5)
myimhist(aux_b)

disp('--------Correlation Coefficient - Plain Image---------');
A = im2double(aux_a);
c_diag = corrcoef(A(1:end-1,1:end-1),A(2:end,2:end))
c_vert = corrcoef(A(1:end-1,:),A(2:end,:))
c_horz = corrcoef(A(:,1:end-1),A(:,2:end))

figure(6)
plot(aux_a(1:100-1,1:100-1),aux_a(2:100,2:100),'k.')
axis([0 260 0 260])

figure(7)
plot(aux_a(1:100-1,1:100),aux_a(2:100,1:100),'k.')
axis([0 260 0 260])

figure(8)
plot(aux_a(1:100,1:100-1),aux_a(1:100,2:100),'k.')
axis([0 260 0 260])

disp('--------Correlation Coefficient - Cipher Image--------');
I = im2double(aux_b);
c_diag2 = corrcoef(I(1:end-1,1:end-1),I(2:end,2:end))
c_vert2 = corrcoef(I(1:end-1,:),I(2:end,:))
c_horz2 = corrcoef(I(:,1:end-1),I(:,2:end))

figure(9)
plot(aux_b(1:100-1,1:100-1),aux_b(2:100,2:100),'k.')
axis([0 260 0 260])

figure(10)
plot(aux_b(1:100-1,1:100),aux_b(2:100,1:100),'k.')
axis([0 260 0 260])

figure(11)
plot(aux_b(1:100,1:100-1),aux_b(1:100,2:100),'k.')
axis([0 260 0 260])
