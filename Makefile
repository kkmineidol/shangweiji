# Makefile for attitude estimator
CC = gcc
CFLAGS = -Wall -Wextra -O2 -std=c99 -lm
SRCDIR = .
OBJDIR = obj

# 源文件
SOURCES = $(SRCDIR)/attitude_estimator.c $(SRCDIR)/test_attitude.c
OBJECTS = $(OBJDIR)/attitude_estimator.o $(OBJDIR)/test_attitude.o
TARGET = attitude_estimator_test

# 创建目标目录
$(shell mkdir -p $(OBJDIR))

# 默认目标
all: $(TARGET)

# 链接可执行文件
$(TARGET): $(OBJECTS)
	$(CC) $(OBJECTS) -o $@ $(CFLAGS)

# 编译源文件
$(OBJDIR)/%.o: $(SRCDIR)/%.c
	$(CC) $(CFLAGS) -c $< -o $@

# 清理
clean:
	rm -f $(OBJECTS) $(TARGET)
	rm -rf $(OBJDIR)

# 运行测试
run: $(TARGET)
	./$(TARGET)

# 安装（复制头文件到系统目录）
install: $(SRCDIR)/attitude_estimator.h
	cp $(SRCDIR)/attitude_estimator.h /usr/local/include/

# 卸载
uninstall:
	rm -f /usr/local/include/attitude_estimator.h

.PHONY: all clean run install uninstall